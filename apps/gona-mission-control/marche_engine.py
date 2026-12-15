"""Observatoire « Intelligence marché » : collecte, base, dédoublonnage, statistiques, valeur du profil, radar, laboratoire, synthèses.

PRIVÉ. Ce module ne contient AUCUNE donnée personnelle : CV, profil, positionnements, base et synthèses vivent hors Git
(MARCHE_ROOT, par défaut ~/.hermes/profiles/gpt5/documents/marche). Bibliothèque standard seulement.

Principes (carte t_ec295da5) :
- une valeur inconnue reste inconnue (None), jamais remplacée par une valeur fictive ;
- un classement n'est affiché que si l'historique de collecte le permet (voir `historique_suffisant`) ;
- TJM annoncés, TJM négociés et salaires sont trois séries séparées, jamais mélangées ;
- une panne de source (HTTP, structure) n'est jamais comptée comme « zéro offre » ;
- aucun envoi, aucune candidature, aucune modification de positionnement : l'engine lit et calcule.
"""
import csv
import datetime as dt
import hashlib
import html
import http.client
import json
import os
import re
import sqlite3
import statistics
import time
import urllib.error
import urllib.request
from pathlib import Path

PROFILE = Path(os.environ.get('GONA_PROFILE_DIR', str(Path.home() / '.hermes/profiles/gpt5')))
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36 ARPAGONA-veille-marche'
SCHEMA_VUE = 'marche-vue-v1'
IA_MIN = 5   # seuil « mission IA pertinente » : IA dans le titre (5), ou compétence IA déclarée (2) + mentions dans le texte (≤2) + autres signaux ; sans titre IA, le maximum hors titre est 4 < 5

# --------------------------------------------------------------------------- utilitaires


def root():
    return Path(os.environ.get('MARCHE_ROOT', str(PROFILE / 'documents/marche')))


def today():
    t = os.environ.get('MARCHE_TODAY')
    return dt.date.fromisoformat(t) if t else dt.date.today()


def now_iso():
    t = os.environ.get('MARCHE_NOW')
    return t if t else dt.datetime.now().astimezone().isoformat(timespec='seconds')


def norm(s):
    s = (s or '').lower()
    for a, b in (('é', 'e'), ('è', 'e'), ('ê', 'e'), ('ë', 'e'), ('à', 'a'), ('â', 'a'), ('ô', 'o'), ('î', 'i'), ('ï', 'i'), ('ù', 'u'), ('û', 'u'), ('ç', 'c'), ('œ', 'oe')):
        s = s.replace(a, b)
    return re.sub(r'[^a-z0-9]+', ' ', s).strip()


def strip_html(s):
    s = re.sub(r'<(br|/p|/li|/div|/h\d)[^>]*>', '\n', s or '', flags=re.I)
    s = re.sub(r'<[^>]+>', ' ', s)
    return re.sub(r'[ \t\r\f\v]+', ' ', html.unescape(s)).strip()


def parse_date(s):
    """Date ISO (jour) depuis ISO, RFC 822 ou epoch ; None si illisible."""
    if s in (None, ''):
        return None
    if isinstance(s, (int, float)) or (isinstance(s, str) and re.fullmatch(r'\d{9,11}', s)):
        try:
            return dt.datetime.fromtimestamp(int(s), dt.timezone.utc).date().isoformat()
        except (ValueError, OSError):
            return None
    m = re.match(r'(\d{4}-\d{2}-\d{2})', str(s))
    if m:
        return m.group(1)
    try:
        from email.utils import parsedate_to_datetime
        return parsedate_to_datetime(str(s)).date().isoformat()
    except (TypeError, ValueError):
        return None


def quantile(vals, q):
    v = sorted(vals)
    if not v:
        return None
    if len(v) == 1:
        return float(v[0])
    k = (len(v) - 1) * q
    f = int(k)
    c = min(f + 1, len(v) - 1)
    return v[f] + (v[c] - v[f]) * (k - f)


def stats(vals):
    """Statistiques descriptives avec effectif et niveau de confiance (aucune valeur si effectif nul)."""
    v = [float(x) for x in vals if x is not None]
    n = len(v)
    if not n:
        return {'n': 0, 'mediane': None, 'p25': None, 'p75': None, 'min': None, 'max': None, 'confiance': 'aucune'}
    return {'n': n, 'mediane': round(statistics.median(v), 1), 'p25': round(quantile(v, .25), 1), 'p75': round(quantile(v, .75), 1),
            'min': min(v), 'max': max(v), 'confiance': confiance(n)}


def confiance(n):
    return 'bonne' if n >= 30 else 'moyenne' if n >= 10 else 'faible' if n >= 5 else 'non établie'


# --------------------------------------------------------------------------- taxonomie publique (aucune donnée privée)

IA_RE = re.compile(r"\b(?:IA|Ia|AI|A\.I\.|RAG|NLP|LLMs?|GenAI|MLOps)\b|(?i:intelligence artificielle|artificial intelligence|machine learning|deep learning|apprentissage automatique|"
                   r"ia g[ée]n[ée]rative|generative ai|gen ai|agentique|agentic|langchain|langgraph|openai|chatgpt|mistral ai|data scien\w+|computer vision|vision par ordinateur|copilot)")
IA_TITRE_RE = re.compile(r"\b(?:IA|Ia|AI|LLMs?|GenAI|MLOps|NLP|RAG)\b|(?i:intelligence artificielle|machine learning|deep learning|data scien\w+|agentique|agentic|g[ée]n[ée]rative|generative)")
IA_COMP = re.compile(r"(?i)intelligence artificielle|machine learning|deep learning|llm|ia g[ée]n[ée]rative|nlp|mlops|data science|generative|langchain|computer vision|ia$|^ia\b|^ai\b")

# (id, libellé, type, regex)
SKILLS = [
    ('python', 'Python', 'tech', r'\bpython\b'), ('rust', 'Rust', 'tech', r'\brust\b'), ('js_ts', 'JavaScript / TypeScript', 'tech', r'\b(javascript|typescript|node\.?js|react)\b'),
    ('java_dotnet', 'Java / .NET', 'tech', r'\b(java|spring boot|\.net|c#)\b'), ('sql', 'SQL / bases de données', 'tech', r'\b(sql|postgres\w*|mysql|oracle|nosql|mongodb)\b'),
    ('spark_databricks', 'Spark / Databricks', 'tech', r'\b(spark|pyspark|databricks|snowflake|dbt|airflow)\b'), ('docker_k8s', 'Docker / Kubernetes', 'tech', r'\b(docker|kubernetes|k8s|helm)\b'),
    ('aws', 'AWS', 'tech', r'\b(aws|amazon web services|bedrock|sagemaker)\b'), ('azure', 'Azure', 'tech', r'\b(azure|azure openai)\b'), ('gcp', 'GCP / Vertex', 'tech', r'\b(gcp|google cloud|vertex)\b'),
    ('pytorch_tf', 'PyTorch / TensorFlow', 'tech', r'\b(pytorch|tensorflow|keras|scikit[- ]learn|xgboost)\b'), ('huggingface', 'Hugging Face', 'tech', r'\bhugging ?face\b|\btransformers\b'),
    ('frameworks_llm', 'LangChain / LangGraph / LlamaIndex', 'tech', r'\b(langchain|langgraph|llamaindex|llama[- ]index|crewai|autogen|semantic kernel)\b'),
    ('api_llm', 'API OpenAI / Azure OpenAI / Gemini', 'tech', r'\b(openai|gpt-?\d?|gemini|azure openai)\b'), ('mistral_claude', 'Mistral / Claude / Anthropic', 'tech', r'\b(mistral|claude|anthropic)\b'),
    ('vector_db', 'Bases vectorielles', 'tech', r'\b(pinecone|weaviate|qdrant|pgvector|chroma|faiss|milvus|vector (db|database|store)|base vectorielle)\b'),
    ('rag', 'RAG', 'tech', r'\brag\b|retrieval[- ]augmented'), ('mlops', 'MLOps', 'tech', r'\b(mlops|mlflow|kubeflow|llmops)\b'),
    ('n8n_lowcode', 'n8n / low-code / automatisation', 'tech', r'\b(n8n|zapier|make\.com|power automate|low[- ]code|no[- ]code|uipath|rpa)\b'), ('mcp', 'MCP', 'tech', r'\bmcp\b|model context protocol'),
    ('api_rest', 'API REST / FastAPI', 'tech', r'\b(api rest|rest api|restful|fastapi|flask|graphql|api)\b'), ('git_cicd', 'Git / CI-CD', 'tech', r'\b(git|gitlab|github|ci/cd|ci-cd|jenkins|devops)\b'),
    ('linux', 'Linux', 'tech', r'\blinux\b'), ('mes_iot', 'MES / SCADA / IoT', 'tech', r'\b(mes|scada|iot|opc[- ]ua|gmao|plc|automate programmable)\b'), ('erp', 'ERP / SAP', 'tech', r'\b(sap|erp|odoo)\b'),
    ('cao', 'CAO / SolidWorks / CATIA', 'tech', r'\b(solidworks|catia|fusion 360|cao|fao|plm|cad|cam)\b'), ('bi', 'Power BI / data viz', 'tech', r'\b(power ?bi|tableau|looker|qlik)\b'),
    ('llm_genai', 'LLM / IA générative', 'competence', r'\b(llms?|genai|gen ai|ia g[ée]n[ée]rative|generative ai|ia generative)\b'),
    ('agents_ia', 'Agents IA / agentique', 'competence', r'\b(agents? ia|ai agents?|agentique|agentic|agents? intelligents?|llm agents?)\b'),
    ('prompt_eng', 'Prompt engineering', 'competence', r'\bprompt(ing)?( engineering)?\b'), ('nlp', 'NLP', 'competence', r'\bnlp\b|traitement du langage'),
    ('vision', 'Vision par ordinateur', 'competence', r'\bcomputer vision\b|vision par ordinateur'), ('ml_data', 'ML / data science', 'competence', r'\b(machine learning|data scien\w+|deep learning|ml engineer)\b'),
    ('data_eng', 'Data engineering', 'competence', r'\b(data engineer\w*|etl|pipelines? de donn[ée]es|data pipeline)\b'),
    ('architecture', 'Architecture (SI / solutions / cloud)', 'competence', r'\b(architect\w*|architecture)\b'), ('cadrage', 'Cadrage de cas d\'usage / discovery', 'competence', r"\b(cadrage|use cases?|cas d.usage|discovery|atelier\w*|roadmap|feuille de route)\b"),
    ('avant_vente', 'Avant-vente / POC / démo', 'competence', r'\b(avant[- ]vente|pr[ée][- ]?sales?|poc|proof of concept|d[ée]mo\w*|prototyp\w+)\b'),
    ('conduite_changement', 'Conduite du changement', 'competence', r'\b(conduite du changement|change management|accompagnement au changement|adoption)\b'),
    ('formation', 'Formation / animation', 'competence', r'\b(formation|formateur|formatrice|trainer|training|enseign\w+|acculturation|p[ée]dagogi\w+)\b'),
    ('gouvernance', 'Gouvernance / RGPD / AI Act', 'competence', r'\b(rgpd|gdpr|ai act|gouvernance (des )?donn[ée]es|data governance|ia responsable|responsible ai|[ée]thique de l.ia|ia de confiance)\b'),
    ('gestion_projet', 'Gestion de projet / agile', 'competence', r'\b(chef de projet|gestion de projet|project manage\w*|agile|scrum|pmo|pilotage de projet)\b'),
    ('produit', 'Product management', 'competence', r'\b(product owner|product manager|po\b|roadmap produit)\b'), ('management', 'Management d\'équipe', 'competence', r'\b(manager|management|encadrement|team lead|lead)\b'),
    ('industrie', 'Industrie / production', 'competence', r'\b(industri\w+|usines?|manufactur\w+|supply chain|ligne de production|site de production|atelier|gmao)\b'), ('anglais', 'Anglais', 'competence', r'\b(anglais|english|fluent)\b'),
]
SKILL_RX = {k: re.compile(rx, re.I) for k, _l, _t, rx in SKILLS}
SKILL_LABEL = {k: l for k, l, _t, _r in SKILLS}
SKILL_KIND = {k: t for k, _l, t, _r in SKILLS}

# Familles de métiers (première correspondance sur le titre). Ordre = priorité.
FAMILLES = [
    ('architecte_ia', 'Architecte IA / solutions IA', r'architect|architecte'),
    ('transformation_ia', 'Transformation / responsable / lead IA', r'transformation|head of|responsable|lead\b|directeur|director|manager|chief|\bcto\b|\bcdo\b|\bcaio\b'),
    ('consultant_ia', 'Consultant / expert IA', r'consultant|conseil|advisor|expert|strategist'),
    ('chef_projet_po', 'Chef de projet / PO / PM IA', r'chef de projet|project manager|product owner|product manager|\bpmo\b|scrum master|\bpo\b'),
    ('formateur_ia', 'Formateur IA', r'formateur|formatrice|trainer|formation'),
    ('data_scientist', 'Data scientist / ML', r'data scien|machine learning|\bml\b|chercheur|research|deep learning|\bnlp\b|computer vision'),
    ('mlops_data_eng', 'MLOps / data engineer', r'mlops|data engineer|llmops|devops|plateforme|platform'),
    ('dev_ia', 'Ingénieur / développeur IA & LLM', r'ing[ée]nieur|developpeur|développeur|developer|engineer|dev\b|full ?stack|backend|software'),
]
FAMILLE_LABEL = {k: l for k, l, _r in FAMILLES}
FAMILLE_RX = [(k, re.compile(r, re.I)) for k, _l, r in FAMILLES]

# Intitulés porteurs testés (carte t_ec295da5). Large = titre ou premières lignes de description.
TITRES_TEST = [
    ('ai_solutions_architect', 'AI Solutions Architect',
     r"(?i)(ai|ia|genai|gen ai|generative)\W+(solutions?\W+)?architect|solutions?\W+architect\w*\W+(.{0,25})?(ai|ia|genai|llm)\b|architecte\W+(de\W+|des\W+)?(solutions?\W+)?(ia|ai|intelligence artificielle|genai)|architecte ia|architecte.{0,25}(ia g[ée]n|llm)"),
    ('ai_transformation_lead', 'AI Transformation Lead',
     r"(?i)transformation\W+(de\W+l.)?(ia|ai)\b|ai\W+transformation|(lead|head|responsable|directeur|director|chief)\W+(of\W+|de\W+l?a?\W*)?(ia|ai|intelligence artificielle|ai transformation)\b|\b(ia|ai)\W+(lead|leader)\b|chef de projet.{0,20}transformation.{0,20}(ia|ai)"),
    ('consultant_ia_industrielle', 'Consultant IA industrielle',
     r"(?i)consultant\w*.{0,50}(ia|ai|intelligence artificielle).{0,60}industr|(ia|ai).{0,12}industriel|ia pour l.industrie|industrial ai|industrie 4\.0.{0,50}(ia|ai)\b|consultant\w*.{0,20}industr\w+.{0,40}(ia|ai)\b"),
]
TITRES_RX = {k: re.compile(r) for k, _l, r in TITRES_TEST}
TITRE_LABEL = {k: l for k, l, _r in TITRES_TEST}

ESN_RX = re.compile(r"(?i)\bESN\b|\bSSII\b|soci[ée]t[ée] de conseil|cabinet de (conseil|recrutement)|conseil en (technologies?|transformation|ing[ée]nierie)|services? num[ée]riques|ing[ée]nierie informatique|"
                    r"portage salarial|d[ée]tachement|r[ée]gie|placement|recrutement|staffing|talent|cabinet|consulting|conseil")
PLATEFORMES = {'free work', 'freework', 'freelance com', 'freelancerepublik', 'freelance republik', 'mon consultant independant', 'malt', 'collective work', 'comet', 'creme de la creme', 'codeur',
               'linkedin', 'hellowork', 'welcome to the jungle', 'indeed', 'apec', 'portage', 'portageo'}
FR_REGIONS = {'ile de france', 'nouvelle aquitaine', 'auvergne rhone alpes', 'occitanie', 'hauts de france', 'provence alpes cote d azur', 'grand est', 'pays de la loire', 'bretagne',
              'normandie', 'bourgogne franche comte', 'centre val de loire', 'corse'}

# Sources non collectées automatiquement (état testé le 15/12/2026) : visibles dans la couverture, jamais passées sous silence.
SOURCES_NON_COUVERTES = [
    {'id': 'malt', 'nom': 'Malt', 'raison': 'Accès automatisé refusé (HTTP 403, contrôle anti-robot) ; pas d\'API publique.', 'testee_le': '2026-12-15'},
    {'id': 'apec', 'nom': 'APEC', 'raison': 'Accès automatisé refusé (HTTP 403).', 'testee_le': '2026-12-15'},
    {'id': 'france-travail', 'nom': 'France Travail (API Offres d\'emploi)', 'raison': 'API officielle sur inscription (identifiants non disponibles).', 'testee_le': '2026-12-15'},
    {'id': 'linkedin', 'nom': 'LinkedIn', 'raison': 'Conditions d\'utilisation interdisant la collecte automatisée ; non collecté.', 'testee_le': '2026-12-15'},
    {'id': 'indeed', 'nom': 'Indeed', 'raison': 'Flux RSS supprimé (HTTP 404) et anti-robot ; non collecté.', 'testee_le': '2026-12-15'},
    {'id': 'wttj', 'nom': 'Welcome to the Jungle', 'raison': 'Pages rendues côté client sans API publique stable ; relevé seulement via vérifications manuelles du cron 18 h.', 'testee_le': '2026-12-15'},
]

# --------------------------------------------------------------------------- base


SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, jour TEXT, declencheur TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS source_runs(id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER, source TEXT, flux TEXT, ts TEXT, jour TEXT, statut TEXT,
  http INTEGER, total_declare INTEGER, recues INTEGER, ia INTEGER, nouvelles INTEGER, erreur TEXT, ms INTEGER, detail TEXT);
CREATE TABLE IF NOT EXISTS annonces(id TEXT PRIMARY KEY, source TEXT, source_id TEXT, url TEXT, titre TEXT, entreprise TEXT, entreprise_cle TEXT, flux TEXT,
  contrats TEXT, publie_le TEXT, premiere_vue TEXT, derniere_vue TEXT, nb_vues INTEGER, lieu TEXT, region TEXT, pays TEXT, teletravail TEXT,
  tjm_min REAL, tjm_max REAL, sal_min REAL, sal_max REAL, devise TEXT, duree TEXT, niveau TEXT, annees_exp REAL, competences TEXT, famille TEXT, titres_porteurs TEXT,
  ia_score INTEGER, intermediaire TEXT, resume TEXT, empreinte TEXT, shingles TEXT, manuel INTEGER DEFAULT 0, verifie INTEGER DEFAULT 0, client_final TEXT);
CREATE INDEX IF NOT EXISTS ix_ann_source ON annonces(source);
CREATE INDEX IF NOT EXISTS ix_ann_pub ON annonces(publie_le);
CREATE TABLE IF NOT EXISTS syntheses(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, periode TEXT, ts TEXT, md TEXT, donnees TEXT, UNIQUE(kind, periode));
CREATE TABLE IF NOT EXISTS planifs(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, tache TEXT, statut TEXT, detail TEXT);
"""


def connect(r=None):
    r = Path(r) if r else root()
    r.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(r, 0o700)
    except OSError:
        pass
    cx = sqlite3.connect(str(r / 'marche.db'), timeout=30)
    cx.row_factory = sqlite3.Row
    cx.executescript(SCHEMA)
    cols = {r[1] for r in cx.execute('PRAGMA table_info(source_runs)')}
    if 'detail' not in cols:   # migration d'une base créée avant l'ajout du détail par requête
        cx.execute('ALTER TABLE source_runs ADD COLUMN detail TEXT')
    try:
        os.chmod(r / 'marche.db', 0o600)
    except OSError:
        pass
    return cx


def sauvegarde(r=None, motif='avant-collecte'):
    """Copie datée de la base (sqlite backup API) ; conserve les 14 plus récentes."""
    r = Path(r) if r else root()
    src = r / 'marche.db'
    if not src.exists():
        return None
    d = r / '_backup'
    d.mkdir(exist_ok=True)
    dst = d / ('marche-%s-%s.db' % (dt.datetime.now().strftime('%Y%m%d-%H%M%S'), motif))
    a = sqlite3.connect(str(src))
    b = sqlite3.connect(str(dst))
    with b:
        a.backup(b)
    a.close()
    b.close()
    olds = sorted(d.glob('marche-*.db'))
    for o in olds[:-14]:
        o.unlink()
    return dst


# --------------------------------------------------------------------------- extraction commune


def ia_score(titre, competences_src, texte):
    s = 0
    if IA_TITRE_RE.search(titre or ''):
        s += IA_MIN
    if any(IA_COMP.search(c or '') for c in (competences_src or [])):
        s += 2
    n = len(IA_RE.findall(texte or ''))
    s += 2 if n >= 3 else 1 if n >= 1 else 0
    return s


def detect_skills(*textes):
    t = ' \n '.join(x for x in textes if x)
    return sorted(k for k, rx in SKILL_RX.items() if rx.search(t))


def detect_famille(titre):
    for k, rx in FAMILLE_RX:
        if rx.search(titre or ''):
            return k
    return 'autre_ia'


def detect_titres(titre, texte=''):
    """Intitulés porteurs : strict = dans le titre ; large = titre + début de description."""
    out = {}
    for k, rx in TITRES_RX.items():
        if rx.search(titre or ''):
            out[k] = 'titre'
        elif rx.search((texte or '')[:400]):
            out[k] = 'texte'
    return out


def detect_years(texte):
    vals = []
    for m in re.finditer(r"(\d{1,2})\s*(?:\+|ans? et plus)?\s*(?:ans?|years?)\s*(?:d['’ ]?\s*)?(?:d['’]?\s*)?(?:exp[ée]rience|of experience|exp\b|minimum)", texte or '', re.I):
        v = int(m.group(1))
        if 1 <= v <= 25:
            vals.append(v)
    for m in re.finditer(r"(?:minimum|au moins|plus de|>|\+)\s*(\d{1,2})\s*(?:ans?|years?)", texte or '', re.I):
        v = int(m.group(1))
        if 1 <= v <= 25:
            vals.append(v)
    return float(min(vals)) if vals else None


def intermediaire(nom, description_entreprise=''):
    n = norm(nom)
    if any(p in n for p in PLATEFORMES):
        return 'plateforme'
    if ESN_RX.search(nom or '') or ESN_RX.search((description_entreprise or '')[:800]):
        return 'esn_cabinet'
    return 'non_determine'


def entreprise_cle(nom):
    stop = {'sas', 'sa', 'sarl', 'groupe', 'group', 'france', 'the', 'et', 'and', 'de', 'du', 'des', 'la', 'le', 'les', 'conseil', 'consulting', 'services', 'solutions',
            'company', 'cabinet', 'recrutement', 'talent', 'ia', 'ai', 'ltd', 'inc', 'gmbh', 'technologies', 'technology', 'digital'}
    toks = [t for t in norm(nom).split() if t not in stop and len(t) > 1]
    return ' '.join(toks[:3])


def titre_norm(t):
    stop = {'h', 'f', 'm', 'x', 'd', 'w', 'mission', 'freelance', 'senior', 'confirme', 'confirmee', 'junior', 'expert', 'cdi', 'cdd', 'remote', 'teletravail', 'france', 'paris', 'de', 'du', 'des',
            'la', 'le', 'les', 'en', 'et', 'and', 'for', 'the', 'a', 'un', 'une', 'e'}
    return ' '.join(x for x in norm(t).split() if x not in stop)


def shingles(texte, k=5):
    w = norm(texte).split()
    if len(w) < k + 10:
        return []
    out = {int(hashlib.md5(' '.join(w[i:i + k]).encode()).hexdigest()[:8], 16) for i in range(len(w) - k + 1)}
    return sorted(out)[:400]   # échantillon borné (ensemble trié : comparable d'une annonce à l'autre)


def aid(source, source_id):
    return hashlib.sha1(('%s|%s' % (source, source_id)).encode()).hexdigest()[:16]


def base_ad(source, source_id, url, titre, entreprise, flux, texte, comp_src=None, **kw):
    comps = detect_skills(titre, ' '.join(comp_src or []), texte)
    ad = {'id': aid(source, source_id), 'source': source, 'source_id': str(source_id), 'url': url, 'titre': (titre or '').strip(), 'entreprise': (entreprise or '').strip(),
          'entreprise_cle': entreprise_cle(entreprise), 'flux': flux, 'contrats': [], 'publie_le': None, 'lieu': None, 'region': None, 'pays': None, 'teletravail': 'inconnu',
          'tjm_min': None, 'tjm_max': None, 'sal_min': None, 'sal_max': None, 'devise': None, 'duree': None, 'niveau': None, 'annees_exp': detect_years(texte),
          'competences': comps, 'famille': detect_famille(titre), 'titres_porteurs': detect_titres(titre, texte), 'ia_score': ia_score(titre, comp_src, texte),
          'intermediaire': 'non_determine', 'resume': re.sub(r'\s+', ' ', texte or '')[:600], 'shingles': shingles(texte), 'manuel': 0, 'verifie': 0, 'client_final': None}
    ad.update(kw)
    return ad


# --------------------------------------------------------------------------- analyseurs de sources


def p_freework(data, flux_req):
    """Free-Work (API publique du site, JSON-LD). Retourne (annonces, total_declare)."""
    mem = data.get('hydra:member')
    if mem is None:
        raise ValueError('structure inattendue : hydra:member absent (%s)' % str(data.get('hydra:description', ''))[:120])
    out = []
    for j in mem:
        texte = ' \n '.join(strip_html(j.get(k) or '') for k in ('description', 'candidateProfile'))
        loc = j.get('location') or {}
        skills = [s.get('name') for s in (j.get('skills') or []) if isinstance(s, dict) and s.get('name')]
        company = j.get('company') or {}
        contrats = j.get('contracts') or []
        rm = j.get('remoteMode')
        tele = {'full': 'full', 'partial': 'partiel', 'none': 'aucun'}.get(rm, 'inconnu')
        fl = 'freelance' if 'contractor' in contrats else 'emploi'
        ad = base_ad('free-work', j.get('id'), 'https://www.free-work.com/fr/tech-it/%s/job-mission/%s' % ((j.get('job') or {}).get('nameForUserSlug') or 'job', j.get('slug')) if j.get('slug') else None,
                     j.get('title'), company.get('name'), fl, texte, skills,
                     contrats=contrats, publie_le=parse_date(j.get('publishedAt')), lieu=loc.get('locality'), region=loc.get('adminLevel1'), pays=loc.get('country') or 'France',
                     teletravail=tele, tjm_min=j.get('minDailySalary'), tjm_max=j.get('maxDailySalary'), sal_min=j.get('minAnnualSalary'), sal_max=j.get('maxAnnualSalary'),
                     devise=j.get('currency') or 'EUR', niveau=j.get('experienceLevel'),
                     duree=('%s %s' % (j.get('durationValue'), j.get('durationPeriod'))) if j.get('durationValue') else None)
        ad['intermediaire'] = intermediaire(company.get('name'), strip_html(company.get('description') or '') + ' ' + strip_html(j.get('companyDescription') or ''))
        if not ad['url']:
            ad['url'] = 'https://www.free-work.com/fr/tech-it/jobs?query=' + str(j.get('slug') or j.get('id'))
        out.append(ad)
    return out, data.get('hydra:totalItems')


def p_remotive(data, flux_req):
    if 'jobs' not in data:
        raise ValueError('structure inattendue : jobs absent')
    out = []
    for j in data['jobs']:
        texte = strip_html(j.get('description') or '')
        sal = j.get('salary') or ''
        ad = base_ad('remotive', j.get('id'), j.get('url'), j.get('title'), j.get('company_name'), 'international', texte, j.get('tags') or [],
                     contrats=[j.get('job_type')] if j.get('job_type') else [], publie_le=parse_date(j.get('publication_date')), lieu=j.get('candidate_required_location'),
                     pays=j.get('candidate_required_location'), teletravail='full')
        _salaire_texte(ad, sal)
        out.append(ad)
    return out, data.get('total-job-count') or data.get('job-count')


def p_arbeitnow(data, flux_req):
    if 'data' not in data:
        raise ValueError('structure inattendue : data absent')
    out = []
    for j in data['data']:
        texte = strip_html(j.get('description') or '')
        ad = base_ad('arbeitnow', j.get('slug'), j.get('url'), j.get('title'), j.get('company_name'), 'international', texte, (j.get('tags') or []) + (j.get('job_types') or []),
                     contrats=j.get('job_types') or [], publie_le=parse_date(j.get('created_at')), lieu=j.get('location'), pays='Allemagne/Europe (déclaré)',
                     teletravail='full' if j.get('remote') else 'inconnu')
        out.append(ad)
    return out, None


def p_wwr(xml_text, flux_req):
    import xml.etree.ElementTree as ET
    if re.search(r'<!(DOCTYPE|ENTITY)', xml_text, re.I):   # flux tiers : toute déclaration DTD/entité est refusée (XXE, expansion d'entités)
        raise ValueError('flux XML refusé : DTD/entités interdites')
    root_ = ET.fromstring(xml_text)
    items = root_.findall('./channel/item')
    out = []
    for it in items:
        t = it.findtext('title') or ''
        company, _, titre = t.partition(':')
        if not titre:
            company, titre = '', t
        texte = strip_html(it.findtext('description') or '')
        link = it.findtext('link') or it.findtext('guid')
        ad = base_ad('weworkremotely', link, link, titre.strip(), company.strip(), 'international', texte, [it.findtext('category') or ''],
                     publie_le=parse_date(it.findtext('pubDate')), lieu=it.findtext('region'), pays=it.findtext('region'), teletravail='full')
        out.append(ad)
    return out, len(items)


def p_remoteok(data, flux_req):
    if not isinstance(data, list):
        raise ValueError('structure inattendue : liste attendue')
    out = []
    for j in data:
        if not isinstance(j, dict) or not j.get('id'):
            continue   # premier élément = mentions légales
        texte = strip_html(j.get('description') or '')
        ad = base_ad('remoteok', j.get('id'), j.get('url'), j.get('position'), j.get('company'), 'international', texte, j.get('tags') or [],
                     publie_le=parse_date(j.get('date')), lieu=j.get('location'), pays=j.get('location'), teletravail='full', devise='USD')
        if j.get('salary_min'):
            ad['sal_min'], ad['sal_max'] = j.get('salary_min'), j.get('salary_max') or None
        out.append(ad)
    return out, len(data) - 1


def p_jobicy(data, flux_req):
    if 'jobs' not in data:
        raise ValueError('structure inattendue : jobs absent')
    out = []
    for j in data['jobs']:
        texte = strip_html(j.get('jobDescription') or j.get('jobExcerpt') or '')
        ad = base_ad('jobicy', j.get('id'), j.get('url'), j.get('jobTitle'), j.get('companyName'), 'international', texte, (j.get('jobIndustry') or []) + (j.get('jobType') or []),
                     publie_le=parse_date(j.get('pubDate')), lieu=j.get('jobGeo'), pays=j.get('jobGeo'), teletravail='full', devise=j.get('salaryCurrency'))
        if j.get('salaryMin'):
            ad['sal_min'], ad['sal_max'] = j.get('salaryMin'), j.get('salaryMax') or None
        out.append(ad)
    return out, data.get('jobCount')


def _salaire_texte(ad, s):
    m = re.findall(r'(\d[\d,.\s]*)\s*(k)?', s or '', re.I)
    nums = []
    for a, k in m:
        try:
            v = float(re.sub(r'[,\s]', '', a))
        except ValueError:
            continue
        nums.append(v * 1000 if k or v < 1000 else v)
    if nums:
        ad['sal_min'], ad['sal_max'] = min(nums), max(nums)
        ad['devise'] = 'USD' if '$' in (s or '') else 'EUR' if '€' in (s or '') else ad.get('devise')


FW_QUERIES = ['intelligence artificielle', 'ia générative', 'llm', 'agent ia', 'machine learning', 'data scientist', 'mlops', 'architecte ia', 'transformation ia', 'ia industrielle', 'rag', 'ia']
FW_PAGES = {'ia': 24}   # "ia" = requête large : jusqu'à 24 pages de 50 ; les autres 4 pages


def build_sources():
    """Définition des sources : id, flux, liste d'URL (page par page) et analyseur."""
    return [
        {'id': 'free-work-freelance', 'flux': 'freelance', 'kind': 'freework', 'contrat': 'contractor', 'parse': p_freework},
        {'id': 'free-work-emploi', 'flux': 'emploi', 'kind': 'freework', 'contrat': 'permanent', 'parse': p_freework},
        {'id': 'remotive', 'flux': 'international', 'kind': 'simple', 'urls': ['https://remotive.com/api/remote-jobs?search=ai&limit=150', 'https://remotive.com/api/remote-jobs?search=llm&limit=100',
                                                                           'https://remotive.com/api/remote-jobs?search=machine%20learning&limit=100'], 'parse': p_remotive, 'fmt': 'json'},
        {'id': 'arbeitnow', 'flux': 'international', 'kind': 'simple', 'urls': ['https://www.arbeitnow.com/api/job-board-api'], 'parse': p_arbeitnow, 'fmt': 'json'},
        {'id': 'weworkremotely', 'flux': 'international', 'kind': 'simple', 'urls': ['https://weworkremotely.com/remote-jobs.rss',
                                                                                   'https://weworkremotely.com/categories/remote-programming-jobs.rss'], 'parse': p_wwr, 'fmt': 'xml'},
        {'id': 'remoteok', 'flux': 'international', 'kind': 'simple', 'urls': ['https://remoteok.com/api'], 'parse': p_remoteok, 'fmt': 'json'},
        {'id': 'jobicy', 'flux': 'international', 'kind': 'simple', 'urls': ['https://jobicy.com/api/v2/remote-jobs?count=50&tag=ai', 'https://jobicy.com/api/v2/remote-jobs?count=50&tag=machine-learning'],
         'parse': p_jobicy, 'fmt': 'json'},
    ]


def http_get(url, headers=None, timeout=30, retries=2):
    """Retourne (statut_http, octets). Lève OSError après épuisement des essais (réseau)."""
    last = None
    for i in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=dict({'User-Agent': UA, 'Accept': 'application/json, application/xml;q=0.9, */*;q=0.5'}, **(headers or {})))
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and i < retries:
                time.sleep(2 * (i + 1))
                last = e
                continue
            return e.code, b''
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as e:   # IncompleteRead, coupure, DNS…
            last = e
            time.sleep(1.5 * (i + 1))
    raise OSError('réseau : %s' % last)


def collect_source(src, fetch=http_get, sleep=0.35):
    """Collecte une source. Retourne dict {statut, http, total, ads, erreur}. Jamais d'exception : une panne est une panne."""
    ads, total, errs, httpc, pages_ok, pages_ko = {}, None, [], None, 0, 0
    seen_q = {}
    try:
        if src['kind'] == 'freework':
            for q, url in _fw_urls(src):
                try:
                    st, body = fetch(url, {'Accept': 'application/ld+json'})
                except (OSError, http.client.HTTPException) as e:
                    pages_ko += 1
                    errs.append(str(e)[:120])
                    continue
                httpc = st
                if st != 200:
                    pages_ko += 1
                    errs.append('HTTP %s (%s)' % (st, q))
                    continue
                try:
                    lst, tot = src['parse'](json.loads(body.decode('utf-8')), src['flux'])
                except (ValueError, KeyError, TypeError) as e:
                    pages_ko += 1
                    errs.append('analyse : %s' % str(e)[:120])
                    continue
                pages_ok += 1
                if q == 'ia' and tot is not None:
                    total = tot
                new = 0
                for a in lst:
                    if a['id'] not in ads:
                        new += 1
                    ads[a['id']] = a
                seen_q[q] = seen_q.get(q, 0) + len(lst)
                if len(lst) < 50:   # dernière page de cette requête : on saute les suivantes
                    _SKIP.add(q)
                time.sleep(sleep)
        else:
            for url in src['urls']:
                try:
                    st, body = fetch(url, {})
                except (OSError, http.client.HTTPException) as e:
                    pages_ko += 1
                    errs.append(str(e)[:120])
                    continue
                httpc = st
                if st != 200:
                    pages_ko += 1
                    errs.append('HTTP %s (%s)' % (st, url.split('//')[1][:40]))
                    continue
                try:
                    payload = json.loads(body.decode('utf-8')) if src['fmt'] == 'json' else body.decode('utf-8')
                    lst, tot = src['parse'](payload, src['flux'])
                except Exception as e:   # noqa: BLE001  (analyse de source tierce : toute erreur = panne, jamais zéro offre)
                    pages_ko += 1
                    errs.append('analyse : %s' % str(e)[:120])
                    continue
                pages_ok += 1
                total = max(total or 0, tot or 0) or total
                for a in lst:
                    ads[a['id']] = a
                time.sleep(sleep)
    except Exception as e:   # noqa: BLE001
        errs.append('inattendu : %s' % str(e)[:150])
        pages_ko += 1
    return {'ads': list(ads.values()), 'total': total, 'http': httpc, 'erreurs': errs, 'pages_ok': pages_ok, 'pages_ko': pages_ko, 'par_requete': seen_q}


_SKIP = set()


def _fw_urls(src):
    for q in FW_QUERIES:
        _SKIP.discard(q)
        for p in range(1, FW_PAGES.get(q, 4) + 1):
            if q in _SKIP:
                break
            yield q, 'https://www.free-work.com/api/job_postings?searchKeywords=%s&contracts=%s&itemsPerPage=50&page=%d' % (urllib.request.quote(q), src['contrat'], p)


def statut_source(res, precedent_recues=None):
    """Distingue panne, zéro offre et succès. Une chute brutale vs la dernière réussite est signalée suspecte."""
    n = len(res['ads'])
    if res['pages_ok'] == 0:
        return 'panne'
    if res['pages_ko'] > 0 and res['pages_ok'] > 0:
        return 'partiel'
    if n == 0:
        return 'zero' if not precedent_recues or precedent_recues < 20 else 'suspect'
    return 'ok'


# --------------------------------------------------------------------------- ingestion


def enregistrer_annonces(cx, ads, jour):
    nouvelles = 0
    for a in ads:
        row = cx.execute('SELECT id, premiere_vue, nb_vues, manuel FROM annonces WHERE id=?', (a['id'],)).fetchone()
        vals = dict(a)
        for k in ('contrats', 'competences', 'titres_porteurs', 'shingles'):
            vals[k] = json.dumps(vals.get(k), ensure_ascii=False)
        if row is None:
            vals.update(premiere_vue=jour, derniere_vue=jour, nb_vues=1)
            cols = list(vals)
            cx.execute('INSERT INTO annonces(%s) VALUES(%s)' % (','.join(cols), ','.join('?' * len(cols))), [vals[c] for c in cols])
            nouvelles += 1
        else:
            sets = {k: v for k, v in vals.items() if k not in ('id', 'premiere_vue', 'nb_vues', 'manuel', 'verifie', 'client_final')}
            sets['derniere_vue'] = jour
            sets['nb_vues'] = (row['nb_vues'] or 0) + (1 if row['premiere_vue'] != jour or True else 0)
            if row['manuel']:   # une fiche saisie à la main n'est jamais écrasée par une source automatique
                continue
            cx.execute('UPDATE annonces SET %s WHERE id=?' % ','.join('%s=?' % k for k in sets), list(sets.values()) + [a['id']])
    return nouvelles


def collecter(r=None, fetch=http_get, declencheur='cron', sources=None, sleep=0.35, rejouer=None):
    """Collecte toutes les sources (ou `sources`), enregistre, archive le brut résumé et retourne le bilan par source.
    `rejouer` = chemin d'un instantané JSON d'une collecte précédente : aucune requête réseau (collecte rejouable)."""
    r = Path(r) if r else root()
    cx = connect(r)
    sauvegarde(r)
    jour = today().isoformat()
    ts = now_iso()
    run_id = cx.execute('INSERT INTO runs(ts,jour,declencheur,note) VALUES(?,?,?,?)', (ts, jour, declencheur, 'rejeu' if rejouer else '')).lastrowid
    bilan = []
    snap = {'ts': ts, 'sources': {}}
    rej = json.loads(Path(rejouer).read_text(encoding='utf-8')) if rejouer else None
    for src in build_sources():
        if sources and src['id'] not in sources:
            continue
        t0 = time.time()
        prev = cx.execute("SELECT recues FROM source_runs WHERE source=? AND statut IN ('ok','partiel') ORDER BY id DESC LIMIT 1", (src['id'],)).fetchone()
        if rej is not None:
            blk = rej['sources'].get(src['id'])
            res = {'ads': (blk or {}).get('ads', []), 'total': (blk or {}).get('total'), 'http': 200, 'erreurs': [] if blk else ['absente de l\'instantané'], 'pages_ok': 1 if blk else 0, 'pages_ko': 0}
        else:
            res = collect_source(src, fetch, sleep)
        st = statut_source(res, prev['recues'] if prev else None)
        ads = res['ads']
        nouvelles = enregistrer_annonces(cx, ads, jour) if st in ('ok', 'partiel', 'zero') else 0
        n_ia = sum(1 for a in ads if a['ia_score'] >= IA_MIN)
        cx.execute('INSERT INTO source_runs(run_id,source,flux,ts,jour,statut,http,total_declare,recues,ia,nouvelles,erreur,ms,detail) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                   (run_id, src['id'], src['flux'], ts, jour, st, res['http'], res['total'], len(ads), n_ia, nouvelles, '; '.join(res['erreurs'][:3]) or None, int((time.time() - t0) * 1000),
                    json.dumps({'par_requete': res.get('par_requete') or {}, 'pages_ok': res['pages_ok'], 'pages_ko': res['pages_ko']})))
        cx.commit()
        snap['sources'][src['id']] = {'total': res['total'], 'ads': ads}
        bilan.append({'source': src['id'], 'statut': st, 'recues': len(ads), 'ia': n_ia, 'nouvelles': nouvelles, 'total_declare': res['total'], 'erreur': '; '.join(res['erreurs'][:2]) or None})
    if rej is None:
        sd = r / 'instantanes'
        sd.mkdir(exist_ok=True)
        (sd / ('%s-%s.json' % (jour, ts[11:19].replace(':', ''))) ).write_text(json.dumps(snap, ensure_ascii=False), encoding='utf-8')
        for old in sorted(sd.glob('*.json'))[:-30]:
            old.unlink()
    cx.close()
    return {'run': run_id, 'jour': jour, 'sources': bilan}


def ajouter_manuel(cx, titre, entreprise, url, flux='freelance', publie_le=None, lieu=None, teletravail='inconnu', tjm_min=None, tjm_max=None, sal_min=None, sal_max=None,
                   texte='', verifie=True, client_final=None, source='web-verifie', intermediaire_=None):
    """Annonce lue et vérifiée à la main (cron 18 h, pages sans API) : source explicite, date de l'annonce obligatoire pour être datée."""
    if not url or not titre:
        raise ValueError('titre et lien obligatoires')
    jour = today().isoformat()
    a = base_ad(source, url, url, titre, entreprise, flux, texte, [], publie_le=parse_date(publie_le), lieu=lieu, teletravail=teletravail, tjm_min=tjm_min, tjm_max=tjm_max,
                sal_min=sal_min, sal_max=sal_max, devise='EUR', pays='France', manuel=1, verifie=1 if verifie else 0, client_final=client_final)
    a['intermediaire'] = intermediaire_ or intermediaire(entreprise)
    existe = cx.execute('SELECT 1 FROM annonces WHERE id=?', (a['id'],)).fetchone()
    if not existe:
        enregistrer_annonces(cx, [a], jour)
        cx.execute('UPDATE annonces SET manuel=1, verifie=? WHERE id=?', (1 if verifie else 0, a['id']))
    cx.commit()
    return a['id'], not existe


# --------------------------------------------------------------------------- dédoublonnage


def _jacc(a, b):
    if not a or not b:
        return 0.0
    sa, sb = set(a), set(b)
    return len(sa & sb) / float(len(sa | sb))


def _tok(s):
    return set(titre_norm(s).split())


def clusteriser(cx):
    """Union-find sur les annonces : republications (même entreprise, titre proche) et multi-intermédiaires/multi-sources
    (même texte). Retourne {id_annonce: (cluster_id, motif)}. Calcul déterministe, rejouable."""
    rows = cx.execute('SELECT id, source, titre, entreprise_cle, publie_le, premiere_vue, shingles, lieu, tjm_min, tjm_max FROM annonces ORDER BY COALESCE(publie_le, premiere_vue), id').fetchall()
    par = {r['id']: r['id'] for r in rows}
    motif = {}

    def find(x):
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x

    def union(a, b, why):
        ra, rb = find(a), find(b)
        if ra == rb:
            return
        keep, drop = (ra, rb) if ra < rb else (rb, ra)
        par[drop] = keep
        motif.setdefault(a, why)
        motif.setdefault(b, why)

    info = {}
    for r in rows:
        info[r['id']] = {'tok': _tok(r['titre']), 'sh': json.loads(r['shingles'] or '[]'), 'cle': r['entreprise_cle'], 'src': r['source'],
                         'date': r['publie_le'] or r['premiere_vue'], 'tn': titre_norm(r['titre']), 'lieu': norm(r['lieu'] or '')}
    b_cle, b_tn, b_band = {}, {}, {}
    for r in rows:
        i = info[r['id']]
        if i['cle']:
            b_cle.setdefault(i['cle'], []).append(r['id'])
        if i['tn']:
            b_tn.setdefault(i['tn'], []).append(r['id'])
        if len(i['sh']) >= 20:
            for off in range(0, 6):
                key = tuple(i['sh'][off * 2: off * 2 + 2]) if len(i['sh']) >= (off + 1) * 2 else None
                if key:
                    b_band.setdefault((off, key), []).append(r['id'])

    def jours(a, b):
        try:
            return abs((dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days)
        except (TypeError, ValueError):
            return 0

    def pairs(bucket):
        for ids in bucket.values():
            if 1 < len(ids) <= 120:
                for x in range(len(ids)):
                    for y in range(x + 1, len(ids)):
                        yield ids[x], ids[y]

    for a, b in pairs(b_cle):   # republication : même entreprise, titre proche
        A, B = info[a], info[b]
        if _jacc(A['tok'], B['tok']) >= 0.85 and jours(A['date'], B['date']) <= 120:
            union(a, b, 'republication')
    for a, b in pairs(b_tn):    # même titre normalisé : même entreprise → republication ; entreprise différente + même lieu → multi-intermédiaire
        A, B = info[a], info[b]
        if A['cle'] == B['cle']:
            if jours(A['date'], B['date']) <= 120:
                union(a, b, 'republication')
        elif A['src'] != B['src'] and A['lieu'] == B['lieu'] and jours(A['date'], B['date']) <= 45 and len(A['tok']) >= 3:
            ra, rb = cx.execute('SELECT tjm_min,tjm_max FROM annonces WHERE id=?', (a,)).fetchone(), cx.execute('SELECT tjm_min,tjm_max FROM annonces WHERE id=?', (b,)).fetchone()
            if (ra['tjm_min'], ra['tjm_max']) == (rb['tjm_min'], rb['tjm_max']) and (ra['tjm_min'] or ra['tjm_max']):
                union(a, b, 'multi-source')
    seen = set()
    for a, b in pairs(b_band):  # même texte (multi-intermédiaires, multi-sources)
        if (a, b) in seen:
            continue
        seen.add((a, b))
        A, B = info[a], info[b]
        if _jacc(A['sh'], B['sh']) >= 0.6 and _jacc(A['tok'], B['tok']) >= 0.4 and jours(A['date'], B['date']) <= 120:
            union(a, b, 'multi-intermediaire' if A['cle'] != B['cle'] else 'republication')
    return {i: (find(i), motif.get(i)) for i in par}


# --------------------------------------------------------------------------- analyse


def _tjm_mid(a):
    lo, hi = a['tjm_min'], a['tjm_max']
    vals = [v for v in (lo, hi) if v]
    if not vals:
        return None
    mid = sum(vals) / len(vals)
    if mid < 150 or mid > 2500:
        return None
    if lo and hi and hi / lo > 2.5:
        return None   # fourchette incohérente (marge d'ESN ou saisie) : écartée, comptée à part
    return mid


def _sal_mid(a):
    if a['devise'] not in (None, 'EUR'):
        return None
    vals = [v for v in (a['sal_min'], a['sal_max']) if v]
    if not vals:
        return None
    mid = sum(vals) / len(vals)
    return mid if 15000 <= mid <= 250000 else None


def charger_clusters(cx):
    """Une ligne par mission distincte (cluster) : représentant = annonce la plus ancienne ; TJM/salaire = médiane des membres."""
    cl = clusteriser(cx)
    rows = {r['id']: dict(r) for r in cx.execute('SELECT * FROM annonces')}
    last_ok = {}   # source d'annonce (ex. free-work) = dernier jour où une de ses collectes (free-work-freelance, free-work-emploi…) a réussi
    for r in cx.execute("SELECT source, MAX(jour) j FROM source_runs WHERE statut IN ('ok','partiel') GROUP BY source"):
        for ann_src in {x['source'] for x in cx.execute('SELECT DISTINCT source FROM annonces')}:
            if r['source'] == ann_src or r['source'].startswith(ann_src + '-'):
                last_ok[ann_src] = max(last_ok.get(ann_src, ''), r['j'])
    groupes = {}
    for i, (c, m) in cl.items():
        groupes.setdefault(c, []).append((i, m))
    out = []
    for c, mem in groupes.items():
        ms = [rows[i] for i, _m in mem]
        ms.sort(key=lambda a: (a['publie_le'] or a['premiere_vue'] or '9999', a['id']))
        rep = dict(ms[0])
        for a in ms:
            a['actif'] = bool(a['manuel']) and (a['derniere_vue'] >= (today() - dt.timedelta(days=21)).isoformat()) or (not a['manuel'] and a['derniere_vue'] == last_ok.get(a['source']))
        tj = [t for t in (_tjm_mid(a) for a in ms) if t]
        sl = [t for t in (_sal_mid(a) for a in ms) if t]
        rep['membres'] = len(ms)
        rep['sources'] = sorted({a['source'] for a in ms})
        rep['entreprises'] = sorted({a['entreprise'] for a in ms if a['entreprise']})
        rep['motifs'] = sorted({m for _i, m in mem if m})
        rep['tjm'] = statistics.median(tj) if tj else None
        rep['tjm_douteux'] = any((a['tjm_min'] or a['tjm_max']) for a in ms) and not tj
        rep['sal'] = statistics.median(sl) if sl else None
        rep['actif'] = any(a['actif'] for a in ms)
        rep['premier_pub'] = min([a['publie_le'] for a in ms if a['publie_le']] or [None] or [None]) if any(a['publie_le'] for a in ms) else None
        rep['date_ref'] = rep['premier_pub'] or min(a['premiere_vue'] for a in ms)
        rep['date_exacte'] = bool(rep['premier_pub'])
        rep['competences'] = sorted({k for a in ms for k in json.loads(a['competences'] or '[]')})
        rep['titres_porteurs'] = {}
        for a in ms:
            for k, v in json.loads(a['titres_porteurs'] or '{}').items():
                if rep['titres_porteurs'].get(k) != 'titre':
                    rep['titres_porteurs'][k] = v
        rep['ia'] = max(a['ia_score'] for a in ms)
        rep['annees_exp'] = next((a['annees_exp'] for a in ms if a['annees_exp']), None)
        inter = {a['intermediaire'] for a in ms}
        rep['intermediaire'] = 'esn_cabinet' if 'esn_cabinet' in inter else 'plateforme' if 'plateforme' in inter else 'non_determine'
        out.append(rep)
    return out


def _couverture(row):
    """Part du total déclaré par la source effectivement lue (requête large « ia » pour Free-Work ; total de l'API sinon). None si inconnue."""
    if not row['total_declare']:
        return None
    try:
        d = json.loads(row['detail'] or '{}')
    except ValueError:
        d = {}
    lu = (d.get('par_requete') or {}).get('ia', row['recues'])
    return round(min(100.0, 100.0 * lu / row['total_declare']), 1)


def historique_suffisant(cx, jours_requis):
    """Jours calendaires couverts par au moins une collecte réussie (premier → dernier)."""
    r = cx.execute("SELECT MIN(jour) a, MAX(jour) b, COUNT(DISTINCT jour) n FROM source_runs WHERE statut IN ('ok','partiel')").fetchone()
    if not r or not r['a']:
        return {'jours': 0, 'collectes': 0, 'suffisant': False, 'requis': jours_requis}
    span = (dt.date.fromisoformat(r['b']) - dt.date.fromisoformat(r['a'])).days + 1
    return {'jours': span, 'collectes': r['n'], 'suffisant': span >= jours_requis and r['n'] >= 3, 'requis': jours_requis, 'depuis': r['a']}


def _in_fr(c):
    return c['pays'] in (None, 'France', '') or norm(c['region'] or '') in FR_REGIONS


def _fenetre(clusters, jours, ref, precedent=False):
    d1 = ref - dt.timedelta(days=jours * (2 if precedent else 1))
    d2 = ref - dt.timedelta(days=jours) if precedent else ref + dt.timedelta(days=1)
    return [c for c in clusters if c['date_ref'] and d1.isoformat() < c['date_ref'] <= d2.isoformat()] if precedent else [c for c in clusters if c['date_ref'] and d1.isoformat() < c['date_ref'] <= d2.isoformat()]


def analyser_marche(cx, clusters=None):
    clusters = clusters if clusters is not None else charger_clusters(cx)
    ref = today()
    pert = [c for c in clusters if c['ia'] >= IA_MIN]
    act = [c for c in pert if c['actif']]
    fr_fl = [c for c in act if c['flux'] == 'freelance' and _in_fr(c)]
    fr_emp = [c for c in act if c['flux'] == 'emploi' and _in_fr(c)]
    intl = [c for c in act if c['flux'] == 'international']
    h30, h90 = historique_suffisant(cx, 30), historique_suffisant(cx, 90)
    # métiers
    metiers = []
    for k, lab in list(FAMILLE_LABEL.items()) + [('autre_ia', 'Autre métier IA')]:
        fl = [c for c in fr_fl if c['famille'] == k]
        em = [c for c in fr_emp if c['famille'] == k]
        if not fl and not em:
            continue
        tj = stats([c['tjm'] for c in fl if c['tjm']])
        sl = stats([c['sal'] for c in em if c['sal']])
        tele = [c['teletravail'] for c in fl + em]
        metiers.append({'id': k, 'label': lab, 'freelance': len(fl), 'emploi': len(em), 'tjm_annonce': tj, 'salaire_annonce': sl,
                        'teletravail': {'full': tele.count('full'), 'partiel': tele.count('partiel'), 'aucun': tele.count('aucun'), 'inconnu': tele.count('inconnu')}})
    metiers.sort(key=lambda m: m['label'])   # ordre alphabétique : pas de classement tant que l'historique est court
    # compétences / technologies
    def freq(lst):
        n = len(lst)
        cnt = {}
        for c in lst:
            for s in c['competences']:
                cnt[s] = cnt.get(s, 0) + 1
        return n, cnt
    n_fl, cnt_fl = freq(fr_fl)
    n_em, cnt_em = freq(fr_emp)
    comp = []
    for k, _l, kind, _r in SKILLS:
        a, b = cnt_fl.get(k, 0), cnt_em.get(k, 0)
        if a or b:
            comp.append({'id': k, 'label': SKILL_LABEL[k], 'type': kind, 'freelance_n': a, 'freelance_pct': round(100 * a / n_fl, 1) if n_fl else None,
                         'emploi_n': b, 'emploi_pct': round(100 * b / n_em, 1) if n_em else None})
    comp.sort(key=lambda x: (-(x['freelance_n'] + x['emploi_n']), x['label']))
    # géographie
    regs = {}
    for c in fr_fl + fr_emp:
        k = c['region'] or ('Non précisée' if c['teletravail'] != 'full' else 'Télétravail complet')
        regs.setdefault(k, {'freelance': 0, 'emploi': 0})
        regs[k][c['flux']] += 1
    geo = {'regions': sorted(({'region': k, **v} for k, v in regs.items()), key=lambda x: (-(x['freelance'] + x['emploi']), x['region'])),
           'teletravail': {f: {t: sum(1 for c in lst if c['teletravail'] == t) for t in ('full', 'partiel', 'aucun', 'inconnu')} for f, lst in (('freelance', fr_fl), ('emploi', fr_emp), ('international', intl))},
           'internationales': len(intl)}
    # rémunération : trois séries distinctes
    tjm_all = stats([c['tjm'] for c in fr_fl if c['tjm']])
    neg = lab_tjm_negocies()
    sal_all = stats([c['sal'] for c in fr_emp if c['sal']])
    tjm_exclus = sum(1 for c in fr_fl if c['tjm_douteux'])
    remu = {'tjm_annonces': dict(tjm_all, sans_tjm=sum(1 for c in fr_fl if not c['tjm'] and not c['tjm_douteux']), exclus_incoherents=tjm_exclus,
                                 note='TJM affichés dans les annonces France (milieu de fourchette). Ce n\'est pas ce qui est payé.'),
            'tjm_negocies': dict(neg, note='TJM réellement négociés, saisis dans le Laboratoire. Aucune estimation.'),
            'salaires_annonces': dict(sal_all, sans_salaire=sum(1 for c in fr_emp if not c['sal']), note='Salaires annuels bruts affichés pour les CDI (France, EUR). Série séparée des TJM.')}
    # tendances
    tend = {}
    for d in (7, 30, 90):
        cur = [c for c in pert if c['date_ref'] and (ref - dt.timedelta(days=d)).isoformat() < c['date_ref'] <= ref.isoformat()]
        prev = [c for c in pert if c['date_ref'] and (ref - dt.timedelta(days=2 * d)).isoformat() < c['date_ref'] <= (ref - dt.timedelta(days=d)).isoformat()]
        vues = [c for c in pert if min(a for a in [c['premiere_vue']]) > (ref - dt.timedelta(days=d)).isoformat()]
        hist = historique_suffisant(cx, d)
        tend['%dj' % d] = {'publiees': len(cur), 'publiees_fl': sum(1 for c in cur if c['flux'] == 'freelance'), 'publiees_emploi': sum(1 for c in cur if c['flux'] == 'emploi'),
                           'periode_precedente': len(prev), 'variation_pct': (round(100 * (len(cur) - len(prev)) / len(prev), 1) if hist['suffisant'] and len(prev) >= 10 else None),
                           'variation_calculee': bool(hist['suffisant'] and len(prev) >= 10),
                           'raison': None if hist['suffisant'] and len(prev) >= 10 else 'historique de collecte insuffisant (%d j sur %d requis, %d collectes) ou période précédente < 10 missions : volumes bruts seulement' % (hist['jours'], d, hist['collectes']),
                           'premieres_vues_collecte': len(vues), 'biais': 'Dates de publication des annonces vues par la collecte ; les annonces retirées avant la première collecte ne sont pas comptées (biais de survie : les périodes anciennes sont sous-estimées).'}
    # couverture réelle
    src_rows = cx.execute("SELECT source, flux, MAX(id) mid FROM source_runs GROUP BY source").fetchall()
    couv = []
    for s in src_rows:
        last = cx.execute('SELECT * FROM source_runs WHERE id=?', (s['mid'],)).fetchone()
        okr = cx.execute("SELECT MAX(ts) t FROM source_runs WHERE source=? AND statut IN ('ok','partiel')", (s['source'],)).fetchone()['t']
        hist = [x['statut'] for x in cx.execute('SELECT statut FROM source_runs WHERE source=? ORDER BY id DESC LIMIT 7', (s['source'],))]
        nb = cx.execute('SELECT COUNT(*) c FROM annonces WHERE source=?', (s['source'],)).fetchone()['c']
        couv.append({'source': s['source'], 'flux': s['flux'], 'statut': last['statut'], 'ts': last['ts'], 'derniere_reussite': okr, 'recues': last['recues'], 'ia': last['ia'],
                     'total_declare': last['total_declare'], 'couverture_pct': _couverture(last),
                     'erreur': last['erreur'], 'historique': hist, 'annonces_en_base': nb})
    manuels = cx.execute("SELECT COUNT(*) c FROM annonces WHERE manuel=1").fetchone()['c']
    cl_total = len(clusters)
    ann_total = cx.execute('SELECT COUNT(*) c FROM annonces').fetchone()['c']
    ia_ann = cx.execute('SELECT COUNT(*) c FROM annonces WHERE ia_score>=%d' % IA_MIN + '').fetchone()['c']
    doublons = sum(c['membres'] - 1 for c in clusters)
    motifs = {}
    for c in clusters:
        for m in c['motifs']:
            motifs[m] = motifs.get(m, 0) + 1
    meta = {'annonces_en_base': ann_total, 'annonces_ia': ia_ann, 'missions_distinctes': cl_total, 'missions_ia_actives': len(act), 'doublons_fusionnes': doublons, 'groupes_par_motif': motifs,
            'france_freelance_actives': len(fr_fl), 'france_emploi_actives': len(fr_emp), 'international_actives': len(intl), 'saisies_manuelles': manuels, 'historique': h30, 'historique_90': h90,
            'derniere_collecte': (cx.execute('SELECT MAX(ts) t FROM runs').fetchone()['t']), 'nb_collectes': cx.execute('SELECT COUNT(*) c FROM runs').fetchone()['c']}
    classement = {'etabli': h30['suffisant'], 'raison': None if h30['suffisant'] else
                  'Classement non établi : %d jour(s) de collecte (%d passage(s)) sur 30 jours requis. Les tableaux sont triés par ordre alphabétique et ne disent rien du « meilleur » métier.' % (h30['jours'], h30['collectes'])}
    return {'meta': meta, 'sources': couv, 'sources_non_couvertes': SOURCES_NON_COUVERTES, 'metiers': metiers, 'competences': comp[:40], 'geographie': geo, 'remuneration': remu,
            'tendances': tend, 'classement': classement, 'echantillons': {'freelance_fr': len(fr_fl), 'emploi_fr': len(fr_emp), 'international': len(intl)}}


# --------------------------------------------------------------------------- profil : valeur et TJM défendable


def lire_json(p, defaut=None):
    try:
        return json.loads(Path(p).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return defaut


def charger_profil(r=None):
    return lire_json((Path(r) if r else root()) / 'profil.json', {})


POIDS = {'prouve': 1.0, 'partiel': 0.5, 'non_prouve': 0.0}


def analyser_valeur(cx, clusters, profil, criteres=None):
    """Compétences prouvées vs exigences, écarts, intitulés porteurs, TJM défendable. Documente calcul, effectifs, confiance."""
    comp_profil = (profil or {}).get('competences', {})
    annees_ia = (profil or {}).get('annees_ia')
    fr_fl = [c for c in clusters if c['ia'] >= IA_MIN and c['actif'] and c['flux'] == 'freelance' and _in_fr(c)]
    fr_all = [c for c in clusters if c['ia'] >= IA_MIN and c['actif'] and c['flux'] in ('freelance', 'emploi') and _in_fr(c)]
    plancher = ((criteres or {}).get('freelance') or {}).get('tjm_min')

    def niveau(k):
        return (comp_profil.get(k) or {}).get('niveau', 'non_prouve')

    def evaluer(lst, label, tid=None):
        n = len(lst)
        res = {'id': tid, 'label': label, 'n_missions': n, 'n_freelance': sum(1 for c in lst if c['flux'] == 'freelance'), 'n_emploi': sum(1 for c in lst if c['flux'] == 'emploi')}
        if not n:
            res.update(statut='aucune annonce', couverture=None, ecarts=[], exigences=[], tjm=stats([]), tjm_defendable=None, confiance='aucune')
            return res
        cnt = {}
        for c in lst:
            for s in c['competences']:
                cnt[s] = cnt.get(s, 0) + 1
        exig = []
        for k, v in sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0])):
            pct = 100.0 * v / n
            if pct >= 15 or v >= 3:
                exig.append({'id': k, 'label': SKILL_LABEL[k], 'type': SKILL_KIND[k], 'n': v, 'pct': round(pct, 1), 'niveau': niveau(k), 'preuve': (comp_profil.get(k) or {}).get('preuve')})
        tot = sum(e['pct'] for e in exig)
        cov = round(100 * sum(e['pct'] * POIDS[e['niveau']] for e in exig) / tot, 1) if tot else None
        ecarts = [e for e in exig if e['niveau'] != 'prouve'][:8]
        tj = stats([c['tjm'] for c in lst if c['tjm'] and c['flux'] == 'freelance'])
        yrs = [c['annees_exp'] for c in lst if c['annees_exp']]
        res.update(couverture=cov, exigences=exig[:14], ecarts=ecarts, tjm=tj, exp_demandee=stats(yrs), statut='évalué')
        # TJM défendable (règle documentée) : plage [P25 ; haut] où haut dépend de la couverture des exigences.
        conf = tj['confiance']
        if tj['n'] < 5 or cov is None:
            res.update(tjm_defendable=None, calcul='Effectif TJM annoncés = %d (< 5) : fourchette non établie, aucune valeur proposée.' % tj['n'])
        else:
            if cov >= 60:
                hi, regle = tj['mediane'], 'couverture ≥ 60 % : de P25 à la médiane annoncée'
            elif cov >= 40:
                hi, regle = round((tj['p25'] + tj['mediane']) / 2, 1), 'couverture 40–60 % : de P25 au milieu [P25 ; médiane]'
            else:
                hi, regle = tj['p25'], 'couverture < 40 % : plafonné au P25 annoncé (écarts trop importants pour viser plus)'
            lo = tj['p25']
            med_y = res['exp_demandee']['mediane']
            note_exp = None
            if annees_ia and med_y and med_y > annees_ia + 2:
                note_exp = 'Les annonces demandent %.0f ans d\'expérience (médiane, n=%d) contre ~%.1f an(s) d\'IA documenté(s) : confiance abaissée d\'un niveau.' % (med_y, res['exp_demandee']['n'], annees_ia)
                conf = {'bonne': 'moyenne', 'moyenne': 'faible', 'faible': 'non établie'}.get(conf, conf)
            res.update(tjm_defendable={'bas': round(lo), 'haut': round(hi), 'regle': regle, 'plancher_ligne': plancher,
                                       'sous_plancher': bool(plancher and hi < plancher)},
                       calcul='P25=%.0f, médiane=%.0f, P75=%.0f sur %d TJM annoncés (milieu de fourchette) ; couverture pondérée=%.0f %% (prouvé=1, partiel=0,5, non prouvé=0 sur les exigences présentes dans ≥15 %% des missions) ; %s.%s' %
                       (tj['p25'], tj['mediane'], tj['p75'], tj['n'], cov, regle, (' ' + note_exp) if note_exp else ''))
        res['confiance'] = conf
        return res

    titres = []
    for k, lab, _r in TITRES_TEST:
        strict = [c for c in fr_all if c['titres_porteurs'].get(k) == 'titre']
        large = [c for c in fr_all if k in c['titres_porteurs']]
        e = evaluer(strict, lab, k)
        e['n_titre_strict'] = len(strict)
        e['n_titre_ou_texte'] = len(large)
        e['international'] = sum(1 for c in clusters if c['ia'] >= IA_MIN and c['actif'] and c['flux'] == 'international' and c['titres_porteurs'].get(k) == 'titre')
        titres.append(e)
    familles = []
    for k, lab in list(FAMILLE_LABEL.items()) + [('autre_ia', 'Autre métier IA')]:
        lst = [c for c in fr_all if c['famille'] == k]
        if lst:
            familles.append(evaluer(lst, lab, k))
    ensemble = evaluer(fr_all, 'Ensemble des missions IA (France)', 'tous')
    # comparaison emploi / freelance (vue privée)
    comp_ef = comparer_emploi_freelance(cx, clusters, profil)
    return {'titres_testes': titres, 'familles': familles, 'ensemble': ensemble, 'comparaison_emploi_freelance': comp_ef,
            'profil_resume': {'competences_prouvees': sum(1 for v in comp_profil.values() if v.get('niveau') == 'prouve'), 'partielles': sum(1 for v in comp_profil.values() if v.get('niveau') == 'partiel'),
                              'annees_ia': annees_ia, 'maj': (profil or {}).get('maj'), 'source': (profil or {}).get('source')},
            'methode': {'ia_pertinente': 'score ≥ 5 : IA dans le titre (5) ; sans titre IA le score maximal est 4 (compétence IA déclarée 2 + mentions dans le texte 2), donc jamais retenu', 'tjm_annonce': 'milieu de fourchette ; écartés : < 150 €, > 2 500 €, ou max/min > 2,5',
                        'couverture': 'moyenne des exigences (présentes dans ≥ 15 % des missions ou ≥ 3 missions) pondérée par leur fréquence × preuve', 'confiance': 'effectif TJM : ≥30 bonne, 10–29 moyenne, 5–9 faible, < 5 non établie',
                        'defendable': 'P25 → médiane/milieu/P25 selon la couverture (≥60 %, 40–60 %, <40 %) ; abaissé si l\'expérience demandée dépasse l\'expérience IA documentée'}}


def comparer_emploi_freelance(cx, clusters, profil, jours_factures=180):
    fl = [c for c in clusters if c['ia'] >= IA_MIN and c['actif'] and c['flux'] == 'freelance' and _in_fr(c) and c['tjm']]
    em = [c for c in clusters if c['ia'] >= IA_MIN and c['actif'] and c['flux'] == 'emploi' and _in_fr(c) and c['sal']]
    t, s = stats([c['tjm'] for c in fl]), stats([c['sal'] for c in em])
    out = {'tjm': t, 'salaire': s, 'jours_factures_hypothese': jours_factures}
    if t['n'] >= 5 and s['n'] >= 5:
        eq = t['mediane'] * jours_factures
        out.update(equivalent_annuel_facture=round(eq), ratio=round(eq / s['mediane'], 2),
                   lecture='Chiffre d\'affaires annuel hypothétique (TJM médian × %d jours) comparé au salaire brut médian annoncé. Indicatif : charges, jours non facturés, protection sociale et fiscalité ne sont PAS comparés.' % jours_factures)
    else:
        out.update(equivalent_annuel_facture=None, ratio=None, lecture='Comparaison non établie : effectifs insuffisants (TJM n=%d, salaires n=%d ; minimum 5 de chaque).' % (t['n'], s['n']))
    return out


# --------------------------------------------------------------------------- radar


def analyser_radar(cx, clusters, contactes=None):
    contactes = {entreprise_cle(x) for x in (contactes or []) if x}
    act = [c for c in clusters if c['ia'] >= IA_MIN and c['actif'] and c['flux'] in ('freelance', 'emploi') and _in_fr(c)]
    par = {}
    for c in act:
        for nom in (c['entreprises'] or ['(inconnu)']):
            k = entreprise_cle(nom) or norm(nom)
            e = par.setdefault(k, {'cle': k, 'nom': nom, 'missions': 0, 'freelance': 0, 'emploi': 0, 'intermediaire': set(), 'regions': set(), 'tjm': [], 'republications': 0, 'liens': [], 'sources': set(), 'competences': {}})
            e['missions'] += 1
            e[c['flux']] += 1
            e['intermediaire'].add(c['intermediaire'])
            if c['region']:
                e['regions'].add(c['region'])
            if c['tjm']:
                e['tjm'].append(c['tjm'])
            e['republications'] += c['membres'] - 1
            e['sources'].update(c['sources'])
            if c['url'] and len(e['liens']) < 3:
                e['liens'].append({'titre': c['titre'], 'url': c['url'], 'date': c['date_ref']})
            for s in c['competences']:
                e['competences'][s] = e['competences'].get(s, 0) + 1
    def fin(e):
        inter = 'esn_cabinet' if 'esn_cabinet' in e['intermediaire'] else 'plateforme' if 'plateforme' in e['intermediaire'] else 'non_determine'
        top = sorted(e['competences'].items(), key=lambda kv: (-kv[1], kv[0]))[:4]
        return {'nom': e['nom'], 'cle': e['cle'], 'missions': e['missions'], 'freelance': e['freelance'], 'emploi': e['emploi'], 'republications': e['republications'], 'intermediaire': inter,
                'regions': sorted(e['regions']), 'tjm': stats(e['tjm']), 'liens': e['liens'], 'sources': sorted(e['sources']), 'deja_contacte': e['cle'] in contactes,
                'competences': [SKILL_LABEL[k] for k, _v in top], 'client_final': 'non vérifié'}
    liste = [fin(e) for e in par.values()]
    recurrents = sorted([e for e in liste if e['missions'] >= 2 or e['republications'] >= 1], key=lambda e: (-e['missions'], -e['republications'], e['nom']))
    esn = sorted([e for e in liste if e['intermediaire'] in ('esn_cabinet', 'plateforme') and e['freelance'] >= 1 and e['missions'] >= 2], key=lambda e: (-e['freelance'], -e['missions'], e['nom']))
    clients = sorted([e for e in liste if e['intermediaire'] == 'non_determine' and e['missions'] >= 1], key=lambda e: (-e['missions'], e['nom']))
    return {'recurrents': recurrents[:30], 'esn_a_cibler': esn[:20], 'employeurs_directs_possibles': clients[:20], 'n_entreprises': len(liste),
            'avertissement': 'Récurrence = ≥ 2 missions distinctes actives ou republication. « Client final » reste « non vérifié » tant qu\'il n\'est pas nommé par l\'annonce ou confirmé à la main. Aucun contact n\'est lancé d\'ici.',
            'regle_contact': 'Les validations de contact existantes s\'appliquent : aucun envoi, aucune relance automatique.'}


# --------------------------------------------------------------------------- laboratoire


def lab_dir(r=None):
    return Path(r) if r else root()


def lab_tjm_negocies(r=None):
    reg = lire_json(lab_dir(r) / 'negocies.json', {'tjm': []})
    vals = [x['tjm'] for x in reg.get('tjm', []) if x.get('tjm')]
    return stats(vals)


DATE_FR = re.compile(r'(\d{1,2})/(\d{1,2})(?:/(\d{4}))?')


def _date_fr(txt, defaut_annee=2026):
    m = DATE_FR.search(txt or '')
    if not m:
        return None
    d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3) or defaut_annee)
    try:
        return dt.date(y, mo, d).isoformat()
    except ValueError:
        return None


ETATS = ['envoye', 'reponse', 'entretien', 'proposition', 'signe']


def etat_depuis_texte(statut):
    """Statut libre du suivi emploi → niveau atteint. « accusé de réception » n'est PAS une réponse."""
    s = norm(statut or '')
    if s.startswith('ecarte') or 'decision thibaud' in s:
        return 'ecarte'
    if re.search(r'\bsigne\b|contrat signe|offre acceptee', s):
        return 'signe'
    if re.search(r'proposition recue|offre recue|promesse', s):
        return 'proposition'
    if re.search(r'entretien (fixe|planifie|realise|obtenu)|rdv (fixe|obtenu)|visio (fixee|planifiee)', s):
        return 'entretien'
    if re.search(r'reponse (recue|negative|positive)|refus recu|retour (recu|negatif)', s):
        return 'reponse'
    if s.startswith('depose') or s.startswith('envoye'):
        return 'envoye'
    return 'non_envoye'


def lire_suivi_emploi(tracker):
    out = []
    try:
        with open(tracker, encoding='utf-8', newline='') as f:
            for row in csv.DictReader(f):
                et = etat_depuis_texte(row.get('statut'))
                out.append({'flux': 'emploi', 'cv': row.get('flux'), 'entreprise': row.get('entreprise'), 'poste': row.get('poste'), 'etat': et,
                            'date_envoi': _date_fr(row.get('statut')) if et not in ('non_envoye', 'ecarte') else None, 'ref': 'tracker:' + (row.get('entreprise') or '')[:40] + '|' + (row.get('poste') or '')[:40]})
    except OSError:
        pass
    return out


def lire_suivi_freelance(feed_dir):
    out = []
    pipe = lire_json(Path(feed_dir) / 'pipeline.json', {})
    offres = pipe.get('offres') if isinstance(pipe, dict) else None
    if isinstance(offres, dict):
        offres = list(offres.values())
    for o in offres or []:
        if o.get('statut') in ('envoye', 'depose', 'reponse', 'entretien', 'proposition', 'signe'):
            et = 'envoye' if o['statut'] in ('envoye', 'depose') else o['statut']
            out.append({'flux': 'freelance', 'entreprise': o.get('entreprise'), 'poste': o.get('poste'), 'etat': et, 'date_envoi': parse_date((o.get('envoi') or {}).get('ts')) or o.get('premiere_vue'),
                        'ref': o.get('id'), 'tjm': (o.get('tjm_min'), o.get('tjm_max'))})
    pi = lire_json(Path(feed_dir) / 'pistes.json', {})
    for p in (pi.get('pistes') if isinstance(pi, dict) else []) or []:
        if p.get('statut') in ('envoye', 'depose', 'reponse', 'entretien', 'proposition', 'signe') and p.get('id'):
            if any(x['ref'] == p['id'] for x in out):
                continue
            out.append({'flux': 'freelance', 'entreprise': p.get('entreprise'), 'poste': p.get('poste'), 'etat': 'envoye' if p['statut'] in ('envoye', 'depose') else p['statut'],
                        'date_envoi': parse_date(p.get('envoye_le')) or None, 'ref': p['id'], 'tjm': None})
    return out


def analyser_labo(r, suivi, delai_jours=14, ref=None):
    """Laboratoire : un positionnement = version CV + intitulé + argumentaire + TJM proposé. Les résultats viennent des suivis réels ;
    l'attribution d'une candidature à un positionnement exige une preuve écrite (attributions.json), sinon « non attribué »."""
    ref = ref or today()
    pos = lire_json(lab_dir(r) / 'positionnements.json', {'positionnements': []}).get('positionnements', [])
    attr = lire_json(lab_dir(r) / 'attributions.json', {'attributions': []}).get('attributions', [])
    par_ref = {a['ref']: a for a in attr if a.get('ref')}
    rows = []
    for p in pos:
        mine = [s for s in suivi if (par_ref.get(s['ref']) or {}).get('positionnement') == p['id']]
        # attribution par version de CV (emploi : colonne « flux » A/B/C du suivi) quand le positionnement le déclare
        if p.get('cv_flux'):
            mine += [s for s in suivi if s['flux'] == 'emploi' and s.get('cv') == p['cv_flux'] and s['ref'] not in par_ref and not any(x is s for x in mine)]
        envoyes = [s for s in mine if s['etat'] in ETATS]
        mature, immature = [], []
        for s in envoyes:
            d = s.get('date_envoi')
            try:
                age = (ref - dt.date.fromisoformat(d)).days if d else None
            except ValueError:
                age = None
            (mature if age is not None and age >= delai_jours else immature).append(s)
        def niveau(lst, lvl):
            idx = ETATS.index(lvl)
            return sum(1 for s in lst if s['etat'] in ETATS and ETATS.index(s['etat']) >= idx)
        res = {'id': p['id'], 'flux': p.get('flux'), 'intitule': p.get('intitule'), 'cv': p.get('cv'), 'argumentaire': p.get('argumentaire'), 'tjm_propose': p.get('tjm_propose'),
               'depuis': p.get('depuis'), 'preuves': p.get('preuves', []),
               'candidatures': len(mine), 'envoyes': len(envoyes), 'non_envoyes': len(mine) - len(envoyes), 'ecartes': sum(1 for s in mine if s['etat'] == 'ecarte'),
               'mures': len(mature), 'immatures': len(immature), 'delai_jours': delai_jours,
               'reponses': niveau(envoyes, 'reponse'), 'entretiens': niveau(envoyes, 'entretien'), 'propositions': niveau(envoyes, 'proposition'), 'signatures': niveau(envoyes, 'signe'),
               'reponses_mures': niveau(mature, 'reponse'), 'taux_reponse_mure': (round(100 * niveau(mature, 'reponse') / len(mature), 1) if len(mature) >= 5 else None),
               'lecture': None, 'lignes': [{'entreprise': s['entreprise'], 'poste': s['poste'], 'etat': s['etat'], 'date_envoi': s.get('date_envoi')} for s in mine][:40]}
        if len(mature) < 5:
            res['lecture'] = 'Aucune conclusion : %d envoi(s) mature(s) (≥ %d j) sur %d envoyé(s) ; minimum 5 matures pour calculer un taux.' % (len(mature), delai_jours, len(envoyes))
        else:
            res['lecture'] = 'Taux de réponse à %d j : %s %% (%d/%d envois matures).' % (delai_jours, res['taux_reponse_mure'], res['reponses_mures'], len(mature))
        rows.append(res)
    attribues = {x['ref'] for x in suivi if x['ref'] in par_ref}
    return {'positionnements': rows, 'non_attribues': [{'entreprise': s['entreprise'], 'poste': s['poste'], 'flux': s['flux'], 'etat': s['etat']} for s in suivi
                                                        if s['etat'] in ETATS and s['ref'] not in par_ref and not any(s['flux'] == 'emploi' and s.get('cv') == p.get('cv_flux') for p in pos if p.get('cv_flux'))][:40],
            'regles': 'Un résultat est compté seulement s\'il vient du suivi réel (preuve d\'envoi). Taux de réponse calculé sur les envois âgés d\'au moins %d jours ; sous 5 envois matures, aucune conclusion. '
                      'L\'attribution d\'une candidature à un positionnement exige une preuve écrite ; sans preuve : « non attribué ».' % delai_jours,
            'tjm_negocies': lire_json(lab_dir(r) / 'negocies.json', {'tjm': []}).get('tjm', [])}


def ecrire_json_atomique(path, data):
    path = Path(path)
    tmp = path.with_suffix('.tmp')
    if path.exists():
        bak = path.parent / '_backup'
        bak.mkdir(exist_ok=True)
        (bak / ('%s.%s' % (path.name, dt.datetime.now().strftime('%Y%m%d-%H%M%S')))).write_bytes(path.read_bytes())
        for old in sorted(bak.glob(path.name + '.*'))[:-20]:
            old.unlink()
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, path)


def lab_ajouter_positionnement(r, p):
    ok = {'id', 'flux', 'intitule', 'cv', 'argumentaire', 'tjm_propose', 'depuis', 'cv_flux', 'preuves'}
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{2,40}', p.get('id') or ''):
        raise ValueError('identifiant invalide (minuscules, chiffres, tirets)')
    if p.get('flux') not in ('emploi', 'freelance'):
        raise ValueError('flux : emploi ou freelance')
    if not (p.get('intitule') or '').strip():
        raise ValueError('intitulé obligatoire')
    d = lire_json(lab_dir(r) / 'positionnements.json', {'positionnements': []})
    d['positionnements'] = [x for x in d['positionnements'] if x['id'] != p['id']] + [{k: v for k, v in p.items() if k in ok}]
    ecrire_json_atomique(lab_dir(r) / 'positionnements.json', d)


def lab_attribuer(r, ref, positionnement, preuve):
    if not (preuve or '').strip():
        raise ValueError('preuve obligatoire : aucune attribution inventée')
    pos = {x['id'] for x in lire_json(lab_dir(r) / 'positionnements.json', {'positionnements': []}).get('positionnements', [])}
    if positionnement not in pos:
        raise ValueError('positionnement inconnu')
    d = lire_json(lab_dir(r) / 'attributions.json', {'attributions': []})
    d['attributions'] = [x for x in d['attributions'] if x['ref'] != ref] + [{'ref': ref, 'positionnement': positionnement, 'preuve': preuve.strip()[:300], 'le': now_iso()}]
    ecrire_json_atomique(lab_dir(r) / 'attributions.json', d)


def lab_negocie(r, ref, tjm, note=''):
    if not isinstance(tjm, (int, float)) or not 150 <= tjm <= 2500:
        raise ValueError('TJM négocié invalide')
    d = lire_json(lab_dir(r) / 'negocies.json', {'tjm': []})
    d['tjm'] = [x for x in d['tjm'] if x['ref'] != ref] + [{'ref': ref, 'tjm': tjm, 'note': note[:200], 'le': now_iso()}]
    ecrire_json_atomique(lab_dir(r) / 'negocies.json', d)


# --------------------------------------------------------------------------- recommandations / synthèses


def recommandations(vue, precedent=None):
    """Recommandations courtes, actionnables, sourcées. Aucune action externe : ce sont des propositions."""
    recs = []
    m, v, rd, lab = vue['marche'], vue['valeur'], vue['radar'], vue['labo']
    ech = m['echantillons']
    # 1. intitulé porteur
    cand = [t for t in v['titres_testes'] if t['n_titre_strict'] >= 5 and t.get('couverture') is not None]
    if cand:
        best = max(cand, key=lambda t: (t['couverture'], t['n_titre_strict']))
        td = best.get('tjm_defendable')
        recs.append({'id': 'intitule', 'titre': 'Intitulé à tester : %s' % best['label'], 'texte': '%d missions France ; ton profil couvre %.0f %% des exigences ; TJM %s.%s' %
                     (best['n_titre_strict'], best['couverture'], ('défendable %d–%d €/j (confiance %s)' % (td['bas'], td['haut'], best['confiance'])) if td else 'non établi',
                      (' Cette fourchette est sous ton plancher de %s €/j.' % td['plancher_ligne']) if td and td.get('sous_plancher') else ''),
                     'action': 'Proposition : l\'ajouter comme positionnement dans le Laboratoire avant tout changement de CV (rien n\'est modifié automatiquement).', 'confiance': best['confiance'], 'sources': ['valeur.titres_testes.' + best['id']]})
    else:
        recs.append({'id': 'intitule', 'titre': 'Intitulés porteurs : données insuffisantes', 'texte': 'Aucun des 3 intitulés testés n\'a 5 missions France actives avec titre explicite (%s).' %
                     ', '.join('%s : %d' % (t['label'], t['n_titre_strict']) for t in v['titres_testes']), 'action': 'Ne rien changer ; relire à la prochaine synthèse.', 'confiance': 'non établie', 'sources': ['valeur.titres_testes']})
    # 2. écart principal
    ens = v['ensemble']
    ec = [e for e in ens.get('ecarts', []) if e['pct'] >= 20]
    if ec:
        e = ec[0]
        recs.append({'id': 'ecart', 'titre': 'Écart principal : %s' % e['label'], 'texte': 'Demandé dans %.0f %% des missions IA France (%d/%d) ; niveau de preuve actuel : %s.' % (e['pct'], e['n'], ens['n_missions'], e['niveau'].replace('_', ' ')),
                     'action': 'Proposition : documenter une preuve réelle (projet, dépôt, atelier) ou ne pas le promettre dans les candidatures.', 'confiance': confiance(ens['n_missions']), 'sources': ['valeur.ensemble.ecarts']})
    # 3. cibles
    cibles = [e for e in rd['esn_a_cibler'] if not e['deja_contacte']][:3]
    if cibles:
        recs.append({'id': 'cibles', 'titre': 'ESN / intermédiaires à cibler', 'texte': ' · '.join('%s (%d missions IA actives%s)' % (e['nom'], e['missions'], ', ' + ', '.join(e['regions'][:1]) if e['regions'] else '') for e in cibles),
                     'action': 'Proposition : préparer un brouillon par cible ; l\'envoi reste soumis à la validation de Thibaud.', 'confiance': 'moyenne' if ech['freelance_fr'] >= 30 else 'faible', 'sources': ['radar.esn_a_cibler']})
    # 4. TJM
    t = m['remuneration']['tjm_annonces']
    if t['n'] >= 5:
        recs.append({'id': 'tjm', 'titre': 'TJM du marché (annoncé)', 'texte': 'Médiane %.0f €/j (P25 %.0f – P75 %.0f), n=%d missions France. Non négocié : %d valeur(s) saisie(s).' % (t['mediane'], t['p25'], t['p75'], t['n'], m['remuneration']['tjm_negocies']['n']),
                     'action': 'Repère seulement ; pas de changement automatique du TJM proposé.', 'confiance': t['confiance'], 'sources': ['marche.remuneration.tjm_annonces']})
    # 5. santé des sources
    pannes = [s for s in m['sources'] if s['statut'] in ('panne', 'suspect', 'partiel')]
    if pannes:
        recs.append({'id': 'sources', 'titre': 'Sources à surveiller', 'texte': ' · '.join('%s : %s%s' % (s['source'], s['statut'], (' (' + s['erreur'][:60] + ')') if s['erreur'] else '') for s in pannes),
                     'action': 'Un statut « panne » n\'est pas « zéro offre » : les chiffres de cette source sont à considérer incomplets.', 'confiance': 'bonne', 'sources': ['marche.sources']})
    # 6. laboratoire
    for p in lab['positionnements']:
        if p['mures'] < 5 and p['envoyes']:
            recs.append({'id': 'labo-' + p['id'], 'titre': 'Laboratoire : %s' % p['intitule'], 'texte': '%d envoi(s), dont %d mature(s) à %d j : aucune conclusion possible.' % (p['envoyes'], p['mures'], p['delai_jours']),
                         'action': 'Attendre ; ne pas comparer les positionnements avant 5 envois matures chacun.', 'confiance': 'non établie', 'sources': ['labo.' + p['id']]})
            break
    return recs


def changements_significatifs(vue, prec):
    """Compare à la synthèse précédente. Seuils prudents (effectifs minimaux) pour éviter le bruit."""
    if not prec:
        return []
    out = []
    a, b = vue['marche'], prec.get('marche') or {}
    for d in ('7j', '30j'):
        t = a['tendances'][d]
        if t.get('variation_calculee') and abs(t['variation_pct'] or 0) >= 30 and t['publiees'] >= 15:
            out.append('Volume de missions IA publiées sur %s : %+.0f %% (%d contre %d).' % (d, t['variation_pct'], t['publiees'], t['periode_precedente']))
    ta, tb = a['remuneration']['tjm_annonces'], (b.get('remuneration') or {}).get('tjm_annonces') or {}
    if ta['n'] >= 15 and tb.get('n', 0) >= 15 and tb.get('mediane'):
        dv = 100 * (ta['mediane'] - tb['mediane']) / tb['mediane']
        if abs(dv) >= 10:
            out.append('TJM médian annoncé : %+.0f %% (%.0f → %.0f €/j).' % (dv, tb['mediane'], ta['mediane']))
    pan_now = {s['source'] for s in a['sources'] if s['statut'] in ('panne', 'suspect')}
    pan_old = {s['source'] for s in (b.get('sources') or []) if s['statut'] in ('panne', 'suspect')}
    for s in sorted(pan_now - pan_old):
        out.append('Nouvelle panne de source : %s.' % s)
    ro = {e['cle'] for e in (prec.get('radar') or {}).get('esn_a_cibler', [])}
    for e in vue['radar']['esn_a_cibler'][:10]:   # même plafond que l'instantané enregistré (10) : pas de fausse nouveauté
        if e['cle'] not in ro and e['missions'] >= 3:
            out.append('Nouvel intermédiaire récurrent : %s (%d missions IA actives).' % (e['nom'], e['missions']))
    return out


def construire_vue(r=None, tracker=None, feed=None, criteres=None):
    """Calcule toute la vue privée (5 sections) et l'écrit dans vue.json (lue par Mission Control)."""
    r = Path(r) if r else root()
    cx = connect(r)
    clusters = charger_clusters(cx)
    profil = charger_profil(r)
    crit = criteres if criteres is not None else lire_json(PROFILE / 'documents/veille18/criteres.json', {})
    marche = analyser_marche(cx, clusters)
    valeur = analyser_valeur(cx, clusters, profil, crit)
    tracker = tracker or PROFILE / 'documents/emploi/tracker.csv'
    feed = feed or PROFILE / 'cockpit/freelance'
    suivi = lire_suivi_emploi(tracker) + lire_suivi_freelance(feed)
    contactes = [s['entreprise'] for s in suivi if s['etat'] in ETATS]
    contactes += [x.get('entreprise') for x in (lire_json(Path(feed) / 'pistes.json', {}).get('pistes') or []) if isinstance(x, dict) and x.get('statut') not in (None, 'a_etudier')]
    radar = analyser_radar(cx, clusters, contactes)
    labo = analyser_labo(r, suivi)
    prev = derniere_synthese(cx, 'hebdo')
    vue = {'schema': SCHEMA_VUE, 'genere_le': now_iso(), 'marche': marche, 'valeur': valeur, 'radar': radar, 'labo': labo}
    vue['recommandations'] = {'items': recommandations(vue), 'hebdo': prev, 'mensuelle': derniere_synthese(cx, 'mensuelle'), 'alerte': derniere_synthese(cx, 'alerte'),
                              'planifications': planifications(cx)}
    cx.close()
    ecrire_json_atomique(r / 'vue.json', vue)
    return vue


def derniere_synthese(cx, kind):
    row = cx.execute('SELECT kind, periode, ts, md FROM syntheses WHERE kind=? ORDER BY id DESC LIMIT 1', (kind,)).fetchone()
    return dict(row) if row else None


def planifications(cx):
    out = []
    for t in ('collecte', 'hebdo', 'mensuelle'):
        row = cx.execute('SELECT ts, statut, detail FROM planifs WHERE tache=? ORDER BY id DESC LIMIT 1', (t,)).fetchone()
        out.append({'tache': t, 'derniere': dict(row) if row else None})
    return out


def noter_planif(cx, tache, statut, detail=''):
    cx.execute('INSERT INTO planifs(ts,tache,statut,detail) VALUES(?,?,?,?)', (now_iso(), tache, statut, detail[:300]))
    cx.commit()


def rendu_md(titre, vue, recs, changements=None, mensuel=False):
    m = vue['marche']
    L = ['# %s' % titre, '']
    L.append('**Conclusion :** %s' % (recs[0]['titre'] + ' — ' + recs[0]['texte'] if recs else 'Aucune recommandation fiable cette période.'))
    L.append('')
    L.append('Base : %d missions IA actives distinctes (France freelance %d, France emploi %d, international %d), %d annonces en base, %d doublons fusionnés. Historique de collecte : %d jour(s), %d passage(s).' %
             (m['meta']['missions_ia_actives'], m['meta']['france_freelance_actives'], m['meta']['france_emploi_actives'], m['meta']['international_actives'], m['meta']['annonces_en_base'],
              m['meta']['doublons_fusionnes'], m['meta']['historique']['jours'], m['meta']['historique']['collectes']))
    if changements:
        L += ['', '## Changements significatifs'] + ['- ' + c for c in changements]
    L += ['', '## Recommandations (propositions, rien n\'est appliqué automatiquement)']
    for i, r in enumerate(recs, 1):
        L.append('%d. **%s** — %s *%s* [confiance : %s ; source : %s]' % (i, r['titre'], r['texte'], r['action'], r['confiance'], ', '.join(r['sources'])))
    if mensuel:
        L += ['', '## Revue mensuelle']
        t = m['tendances']
        for d in ('7j', '30j', '90j'):
            L.append('- Missions IA publiées sur %s : %d (%s)' % (d, t[d]['publiees'], ('variation %+.0f %%' % t[d]['variation_pct']) if t[d]['variation_calculee'] else t[d]['raison']))
        L.append('- Sources : ' + ' ; '.join('%s %s' % (s['source'], s['statut']) for s in m['sources']))
        for p in vue['labo']['positionnements']:
            L.append('- Laboratoire « %s » : %d envoi(s), %d mature(s). %s' % (p['intitule'], p['envoyes'], p['mures'], p['lecture']))
        L.append('- Limites : ' + m['classement']['raison'] if not m['classement']['etabli'] else '- Classement établi (≥ 30 jours).')
    return '\n'.join(L) + '\n'


def synthese(kind, r=None, **kw):
    """kind = hebdo | mensuelle | alerte. Idempotent par période (ISO semaine / mois / jour) ; `forcer` pour recalculer."""
    r = Path(r) if r else root()
    forcer = kw.pop('forcer', False)
    cx = connect(r)
    ref = today()
    periode = {'hebdo': '%d-W%02d' % ref.isocalendar()[:2], 'mensuelle': ref.strftime('%Y-%m'), 'alerte': ref.isoformat()}[kind]
    ex = cx.execute('SELECT id FROM syntheses WHERE kind=? AND periode=?', (kind, periode)).fetchone()
    prec = cx.execute('SELECT donnees FROM syntheses WHERE kind IN (?,?) AND periode<>? ORDER BY id DESC LIMIT 1', ('hebdo', 'mensuelle', periode)).fetchone()
    prec_vue = json.loads(prec['donnees']) if prec and prec['donnees'] else None
    cx.close()
    if ex and not forcer:
        return {'statut': 'deja_fait', 'periode': periode}
    vue = construire_vue(r, **kw)
    ch = changements_significatifs(vue, prec_vue)
    recs = recommandations(vue)
    if kind == 'alerte' and not ch:
        cx = connect(r)
        noter_planif(cx, 'alerte', 'rien', 'aucun changement significatif')
        cx.close()
        return {'statut': 'rien', 'periode': periode}
    titre = {'hebdo': 'Intelligence marché — synthèse hebdomadaire %s' % periode, 'mensuelle': 'Intelligence marché — revue mensuelle %s' % periode, 'alerte': 'Intelligence marché — changement significatif %s' % periode}[kind]
    md = rendu_md(titre, vue, recs, ch, mensuel=(kind == 'mensuelle'))
    cx = connect(r)
    cx.execute('INSERT OR REPLACE INTO syntheses(kind,periode,ts,md,donnees) VALUES(?,?,?,?,?)', (kind, periode, now_iso(), md, json.dumps({'marche': {k: vue['marche'][k] for k in ('tendances', 'remuneration', 'sources', 'echantillons')}, 'radar': {'esn_a_cibler': vue['radar']['esn_a_cibler'][:10]}}, ensure_ascii=False)))
    cx.commit()
    cx.close()
    sd = r / 'syntheses'
    sd.mkdir(exist_ok=True)
    (sd / ('%s-%s.md' % (kind, periode))).write_text(md, encoding='utf-8')
    vue = construire_vue(r, **kw)   # intègre la synthèse qui vient d'être écrite dans vue.json
    return {'statut': 'fait', 'periode': periode, 'fichier': str(sd / ('%s-%s.md' % (kind, periode))), 'changements': ch, 'recommandations': len(recs)}


def brief_ligne(r=None):
    """Ligne du brief 07:30 : lit vue.json et la dernière synthèse. Aucune recherche, aucun réseau."""
    r = Path(r) if r else root()
    vue = lire_json(r / 'vue.json')
    if not vue:
        return '📊 Marché : aucune collecte enregistrée.'
    m = vue['marche']
    pannes = [s['source'] for s in m['sources'] if s['statut'] in ('panne', 'suspect')]
    parts = ['📊 Marché IA : %d missions actives (FR freelance %d, FR emploi %d) · collecte du %s' % (m['meta']['missions_ia_actives'], m['meta']['france_freelance_actives'], m['meta']['france_emploi_actives'], (m['meta']['derniere_collecte'] or '?')[:10])]
    if pannes:
        parts.append('sources en panne : ' + ', '.join(pannes))
    h = (vue.get('recommandations') or {}).get('hebdo')
    if h:
        concl = re.search(r'\*\*Conclusion :\*\* (.+)', h['md'])
        parts.append('synthèse %s : %s' % (h['periode'], concl.group(1)[:220] if concl else 'voir l\'onglet Marché'))
    al = (vue.get('recommandations') or {}).get('alerte')
    if al and al['periode'] == today().isoformat():
        parts.append('⚠ changement significatif aujourd\'hui (onglet Marché)')
    return '\n'.join(parts) if len(parts) == 1 else parts[0] + '\n  ' + '\n  '.join(parts[1:])


# --------------------------------------------------------------------------- ligne de commande (crons et Mission Control)


def _ctx_18h(vue, bilan):
    """Bloc court injecté au cron 18 h : l'agent sait ce que la collecte automatique a déjà lu et comment ajouter une offre vue à la main."""
    m = vue['marche']
    L = ['MARCHÉ (collecte automatique, dernier passage : %s) :' % ((vue['marche']['meta']['derniere_collecte'] or '?')[:16].replace('T', ' '))]
    for b in bilan['sources']:
        L.append('  - %s : %s, %d lues, %d IA, %d nouvelles%s' % (b['source'], b['statut'], b['recues'], b['ia'], b['nouvelles'], (' [' + b['erreur'][:70] + ']') if b['erreur'] else ''))
    L.append('  Un statut « panne » ou « suspect » n\'est PAS « zéro offre ». Missions IA actives distinctes : %d (FR freelance %d, FR emploi %d).' %
             (m['meta']['missions_ia_actives'], m['meta']['france_freelance_actives'], m['meta']['france_emploi_actives']))
    L.append('  Offre IA pertinente vue sur une page sans API (employeur, WTTJ, plateforme), MÊME hors critères de candidature : `/home/thibaud/projects/gona-mission-control/marche_engine.py ajouter --json \'{"titre":..,"entreprise":..,"url":..,"flux":"freelance|emploi","publie_le":"AAAA-MM-JJ","lieu":..,"teletravail":"full|partiel|aucun|inconnu","tjm_min":..,"tjm_max":..,"texte":"extrait"}\'` '
             '(date de l\'annonce et lien obligatoires ; rien n\'est envoyé, aucune candidature).')
    return '\n'.join(L)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description='Observatoire Intelligence marché (privé)')
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('collecter'); c.add_argument('--rejouer'); c.add_argument('--sources'); c.add_argument('--declencheur', default='manuel')
    c = sub.add_parser('cron-18h')   # collecte + vue + alerte ; imprime le contexte (cron « collecte » sans agent : sortie ignorée)
    sub.add_parser('ctx-18h')        # lit la dernière collecte, aucun réseau : contexte du cron agent de 18 h
    sub.add_parser('vue')
    for k in ('hebdo', 'mensuelle', 'alerte'):
        c = sub.add_parser(k); c.add_argument('--forcer', action='store_true')
    c = sub.add_parser('cron-synthese'); c.add_argument('kind', choices=['hebdo', 'mensuelle']); c.add_argument('--forcer', action='store_true')
    sub.add_parser('brief')
    sub.add_parser('statut')
    c = sub.add_parser('ajouter'); c.add_argument('--json', required=True)
    c = sub.add_parser('lab-positionnement'); c.add_argument('--json', required=True)
    c = sub.add_parser('lab-attribuer'); c.add_argument('--ref', required=True); c.add_argument('--pos', required=True); c.add_argument('--preuve', required=True)
    c = sub.add_parser('lab-negocie'); c.add_argument('--ref', required=True); c.add_argument('--tjm', type=float, required=True); c.add_argument('--note', default='')
    a = ap.parse_args(argv)
    r = root()
    if a.cmd == 'collecter':
        b = collecter(r, declencheur=a.declencheur, sources=a.sources.split(',') if a.sources else None, rejouer=a.rejouer)
        construire_vue(r)
        print(json.dumps(b, ensure_ascii=False))
    elif a.cmd == 'cron-18h':
        cx = connect(r)
        try:
            b = collecter(r, declencheur='cron-18h')
            vue = construire_vue(r)
            ch = []
            try:
                synthese('alerte', r)   # changement significatif depuis la dernière synthèse : écrit seulement s'il y en a un
            except Exception as e:   # noqa: BLE001  (l'alerte ne doit jamais casser la veille)
                ch = ['alerte non évaluée : %s' % e]
            noter_planif(cx, 'collecte', 'ok' if all(x['statut'] in ('ok', 'zero') for x in b['sources']) else 'partiel', ' '.join('%s=%s' % (x['source'], x['statut']) for x in b['sources']))
            print(_ctx_18h(vue, b))
        except Exception as e:   # noqa: BLE001
            noter_planif(cx, 'collecte', 'echec', str(e))
            print('MARCHÉ : collecte automatique en échec (%s). Le signaler dans le rapport ; ne pas inventer de chiffres.' % str(e)[:160])
        finally:
            cx.close()
    elif a.cmd == 'ctx-18h':
        vue = lire_json(r / 'vue.json')
        if not vue:
            print('MARCHÉ : aucune collecte enregistrée.')
        else:
            cx = connect(r)
            rows = cx.execute('SELECT * FROM source_runs WHERE run_id=(SELECT MAX(id) FROM runs)').fetchall()
            cx.close()
            bilan = {'sources': [{'source': x['source'], 'statut': x['statut'], 'recues': x['recues'], 'ia': x['ia'], 'nouvelles': x['nouvelles'], 'erreur': x['erreur']} for x in rows]}
            jour_c = (vue['marche']['meta']['derniere_collecte'] or '')[:10]
            print(_ctx_18h(vue, bilan) + ('' if jour_c == today().isoformat() else '\n  ⚠ Dernière collecte automatique : %s (pas celle d\'aujourd\'hui) : le dire, ne pas inventer.' % jour_c))
    elif a.cmd == 'vue':
        v = construire_vue(r)
        print('vue.json écrite : %d missions IA actives' % v['marche']['meta']['missions_ia_actives'])
    elif a.cmd in ('hebdo', 'mensuelle', 'alerte'):
        print(json.dumps(synthese(a.cmd, r, forcer=a.forcer), ensure_ascii=False))
    elif a.cmd == 'cron-synthese':
        cx = connect(r)
        try:
            res = synthese(a.kind, r, forcer=a.forcer)
            noter_planif(cx, a.kind, 'ok' if res['statut'] in ('fait', 'deja_fait') else res['statut'], json.dumps(res, ensure_ascii=False))
            print('' if res['statut'] != 'fait' else '')   # silencieux : le brief de 07:30 lit la synthèse
        except Exception as e:   # noqa: BLE001
            noter_planif(cx, a.kind, 'echec', str(e))
            print('MARCHÉ : synthèse %s en échec (%s).' % (a.kind, str(e)[:200]))
        finally:
            cx.close()
    elif a.cmd == 'brief':
        print(brief_ligne(r))
    elif a.cmd == 'statut':
        cx = connect(r)
        for row in cx.execute('SELECT source, statut, recues, ia, ts FROM source_runs WHERE id IN (SELECT MAX(id) FROM source_runs GROUP BY source)'):
            print(dict(row))
        print('annonces:', cx.execute('SELECT COUNT(*) FROM annonces').fetchone()[0], '| planifs:', json.dumps(planifications(cx), ensure_ascii=False))
        cx.close()
    elif a.cmd == 'ajouter':
        d = json.loads(a.json)
        cx = connect(r)
        sauvegarde(r, 'avant-ajout')
        try:
            i, neuf = ajouter_manuel(cx, d.get('titre'), d.get('entreprise'), d.get('url'), flux=d.get('flux', 'freelance'), publie_le=d.get('publie_le'), lieu=d.get('lieu'),
                                     teletravail=d.get('teletravail', 'inconnu'), tjm_min=d.get('tjm_min'), tjm_max=d.get('tjm_max'), sal_min=d.get('sal_min'), sal_max=d.get('sal_max'),
                                     texte=d.get('texte', ''), client_final=d.get('client_final'))
        except ValueError as e:
            print('REFUSÉ : %s' % e)
            return 2
        finally:
            cx.close()
        construire_vue(r)
        print(json.dumps({'id': i, 'nouvelle': neuf}))
    elif a.cmd == 'lab-positionnement':
        lab_ajouter_positionnement(r, json.loads(a.json))
        construire_vue(r)
        print('ok')
    elif a.cmd == 'lab-attribuer':
        lab_attribuer(r, a.ref, a.pos, a.preuve)
        construire_vue(r)
        print('ok')
    elif a.cmd == 'lab-negocie':
        lab_negocie(r, a.ref, a.tjm, a.note)
        construire_vue(r)
        print('ok')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
