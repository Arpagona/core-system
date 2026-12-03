// Variante visuelle : ?ui=a|b (mémorisée), sinon A. Un seul choix de défaut à changer ici.
(function(){try{var q=new URLSearchParams(location.search).get('ui');if(q==='a'||q==='b')localStorage.setItem('gona-ui',q);var u=localStorage.getItem('gona-ui');document.documentElement.dataset.ui=(u==='a'||u==='b')?u:'a';}catch(e){document.documentElement.dataset.ui='a';}})();
