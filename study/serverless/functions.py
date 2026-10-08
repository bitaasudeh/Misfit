"""Function registry for the serverless side of the study.

Every function body is taken verbatim from its benchmark suite; only the transport
(S3, gRPC, MongoDB) is replaced by local files so all functions run under one uniform
HTTP handler, like OpenFaaS's of-watchdog.

  fb_*  FunctionBench   github.com/kmu-bigdata/serverless-faas-workbench  aws/cpu-memory
  vs_*  vSwarm          github.com/vhive-serverless/vSwarm                benchmarks/*/python/server.py
"""
import importlib, os, sys, uuid, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")


def _fb(name):
    d = os.path.join(HERE, "fn", "fb_" + name)
    if d not in sys.path:
        sys.path.insert(0, d)
    mod = importlib.import_module("lambda_function")
    sys.path.remove(d)
    sys.modules.pop("lambda_function", None)
    return mod


# ---------------- FunctionBench (event shapes from each lambda_handler) ----------------
def fb_float_operation(ev):  return _fb("float_operation").lambda_handler({"n": ev.get("n", 1_000_000)}, None)
def fb_linpack(ev):          return _fb("linpack").lambda_handler({"n": ev.get("n", 1000)}, None)
def fb_matmul(ev):           return _fb("matmul").lambda_handler({"n": ev.get("n", 1000)}, None)
def fb_pyaes(ev):            return _fb("pyaes").lambda_handler({"length_of_message": ev.get("length", 1000),
                                                                 "num_of_iterations": ev.get("iters", 50)}, None)
def fb_chameleon(ev):        return _fb("chameleon").lambda_handler({"num_of_rows": ev.get("rows", 200),
                                                                     "num_of_cols": ev.get("cols", 200)}, None)

def fb_image_processing(ev):
    # original downloads from S3 into /tmp, then calls image_processing(); we copy locally
    import shutil
    m = _fb("image_processing")
    p = f"/tmp/{uuid.uuid4()}image.jpg"
    shutil.copy(os.path.join(DATA, "image.jpg"), p)
    latency, paths = m.image_processing("image.jpg", p)
    return latency

def fb_video_processing(ev):
    import shutil
    m = _fb("video_processing")
    p = f"/tmp/{uuid.uuid4()}video.mp4"
    shutil.copy(os.path.join(DATA, "SampleVideo_1280x720_10mb.mp4"), p)
    latency, out = m.video_processing("video.mp4", p)
    return latency

def fb_model_training(ev):
    # verbatim logic from aws/cpu-memory/model_training; S3 -> local CSV,
    # sklearn.externals.joblib (removed from scikit-learn) -> joblib
    import re, time, joblib, pandas as pd
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    cleanup_re = re.compile('[^a-z]+')
    def cleanup(s):
        return cleanup_re.sub(' ', s.lower()).strip()
    df = pd.read_csv(os.path.join(DATA, "reviews10mb.csv"))
    start = time.time()
    df['train'] = df['Text'].apply(cleanup)
    tfidf = TfidfVectorizer(min_df=100).fit(df['train'])
    train = tfidf.transform(df['train'])
    model = LogisticRegression()
    model.fit(train, df['Score'])
    latency = time.time() - start
    joblib.dump(model, "/tmp/lr_model.pk")
    return latency


# ---------------- vSwarm (core function bodies from server.py) ----------------
def _vs_fibonacci(num):
    num1 = 0; num2 = 1; sum = 0
    for i in range(num):
        sum = num1 + num2; num1 = num2; num2 = sum
    return num1

def vs_fibonacci(ev):
    x = int(ev.get("x", 10000))
    y = _vs_fibonacci(x)
    return "fn: Fib: y = fib(x) | x: %i y: %i | runtime: python" % (x, y % 10**9)

def vs_aes(ev):
    import pyaes
    KEY = b'\xa1\xf6%\x8c\x87}_\xcd\x89dHE8\xbf\xc9,'
    plaintext = ev.get("plaintext", "defaultplaintext" * 64)
    counter = pyaes.Counter(initial_value=0)
    aes = pyaes.AESModeOfOperationCTR(KEY, counter=counter)
    ciphertext = aes.encrypt(plaintext)
    return f"fn: AES | len: {len(ciphertext)} | runtime: Python"

class _Empty: pass

def _generatePolicy(principalId, effect, resource):
    authResponse = _Empty(); authResponse.principalId = principalId
    if effect and resource:
        policyDocument = _Empty(); policyDocument.Version = '2012-10-17'; policyDocument.Statement = [None]
        statementOne = _Empty(); statementOne.Action = 'execute-api:Invoke'
        statementOne.Effect = effect; statementOne.Resource = resource
        policyDocument.Statement[0] = statementOne; authResponse.policyDocument = policyDocument
    authResponse.context = {"stringKey": "stringval", "numberKey": 123, "booleanKey": True}
    return authResponse

def vs_auth(ev):
    token = ev.get("token", "allow"); resource = ev.get("resource", "arn:aws:execute-api:test")
    if 'allow' in token:
        resp = _generatePolicy('user', 'Allow', resource).__dict__
        return "fn: Auth | token: {} | resp: {} | runtime: python".format(token, str(resp))
    elif 'deny' in token:
        resp = _generatePolicy('user', 'Deny', resource).__dict__
        return "fn: Auth | token: {} | resp: {} | runtime: python".format(token, str(resp))
    return "Unauthorized"

def vs_compression(ev):
    file_path = os.path.join(DATA, "metamorphosis.txt")
    with open(file_path, 'rb') as f:
        data = f.read()
        compressed = zlib.compress(data, zlib.Z_BEST_COMPRESSION)
    return f"python.compression.{file_path} {len(compressed)}"

def vs_image_rotate(ev):
    from PIL import Image, ImageFilter
    img = Image.open(os.path.join(DATA, "image.jpg"))  # vSwarm's own images are LFS pointers in the repo
    img = img.filter(ImageFilter.BLUR)
    img = img.filter(ImageFilter.MinFilter)
    img = img.filter(ImageFilter.EDGE_ENHANCE_MORE)
    img = img.filter(ImageFilter.SHARPEN)
    img = img.transpose(Image.ROTATE_90)
    return "python.image_rotate.image.jpg"

def vs_video_processing(ev):
    import cv2
    video = cv2.VideoCapture(os.path.join(DATA, "SampleVideo_1280x720_10mb.mp4"))
    width = int(video.get(3)); height = int(video.get(4))
    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    result_video = cv2.VideoWriter(f"/tmp/{uuid.uuid4()}.mp4", fourcc, 20.0, (width, height))
    for _ in range(int(ev.get("num_frames", 30))):   # vSwarm default --num_frames
        success, frame = video.read()
        if not success: break
        result_video.write(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))
    video.release(); result_video.release()
    return "python.video_processing.default.mp4"


FUNCTIONS = {k: v for k, v in globals().items() if k.startswith(("fb_", "vs_")) and callable(v)}
