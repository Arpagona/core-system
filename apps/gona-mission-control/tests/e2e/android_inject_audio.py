"""Injecte un WAV (mono PCM16) dans le micro virtuel de l'émulateur Android par gRPC (injectAudio), paquets de 20 ms en temps réel.
Usage : uv run --with grpcio --with grpcio-tools python android_inject_audio.py <fichier.wav>
Les stubs sont générés à la volée depuis les .proto de l'émulateur (~/Android/Sdk/emulator/lib). Jeton lu dans /run/user/<uid>/avd/running/pid_*.ini."""
import glob, os, re, sys, tempfile, time, wave
import importlib.resources
from grpc_tools import protoc
lib = os.path.expanduser('~/Android/Sdk/emulator/lib'); tmp = tempfile.mkdtemp()
wk = str(importlib.resources.files('grpc_tools') / '_proto')
assert protoc.main(['', '-I' + lib, '-I' + wk, '--python_out=' + tmp, '--grpc_python_out=' + tmp, lib + '/emulator_controller.proto']) == 0
sys.path.insert(0, tmp)
import grpc, emulator_controller_pb2 as pb, emulator_controller_pb2_grpc as rpc  # noqa: E402
ini = open(glob.glob('/run/user/%d/avd/running/pid_*.ini' % os.getuid())[0]).read()
tok = re.search(r'^grpc.token=(.*)$', ini, re.M).group(1); port = int(re.search(r'^grpc.port=(\d+)', ini, re.M).group(1))
w = wave.open(sys.argv[1]); assert w.getnchannels() == 1 and w.getsampwidth() == 2
rate = w.getframerate(); data = w.readframes(w.getnframes())
stub = rpc.EmulatorControllerStub(grpc.insecure_channel('127.0.0.1:%d' % port))
fmt = pb.AudioFormat(samplingRate=rate, channels=pb.AudioFormat.Mono, format=pb.AudioFormat.AUD_FMT_S16, mode=pb.AudioFormat.MODE_REAL_TIME)
def gen():
    step = rate // 50 * 2; t0 = time.time(); n = 0
    for i in range(0, len(data), step):
        yield pb.AudioPacket(format=fmt, timestamp=int(time.time() * 1e6), audio=data[i:i + step])
        n += 1; d = t0 + n * 0.02 - time.time()
        if d > 0: time.sleep(d)
stub.injectAudio(gen(), metadata=(('authorization', 'Bearer ' + tok),), timeout=60)
print('injecté', len(data) / 2 / rate, 's')
