"""Export the kept MuRIL detector to ONNX, quantise to int8, and check it scores the test set like PyTorch."""
import json, sys
import numpy as np, onnxruntime as ort, torch
from onnxruntime.quantization import QuantType, quantize_dynamic
from transformers import AutoModelForSequenceClassification, AutoTokenizer
sys.path.insert(0, "/tmp/research_1")
from eou_test_set import E
src, out = sys.argv[1], sys.argv[2]
tok = AutoTokenizer.from_pretrained(src)
model = AutoModelForSequenceClassification.from_pretrained(src).eval()
enc = tok(["mysuru chalo"], return_tensors="pt")
torch.onnx.export(model, (enc["input_ids"], enc["attention_mask"], enc["token_type_ids"]), f"{out}/model.onnx",
                  input_names=["input_ids", "attention_mask", "token_type_ids"], output_names=["logits"],
                  dynamic_axes={k: {0: "b", 1: "t"} for k in ["input_ids", "attention_mask", "token_type_ids"]} | {"logits": {0: "b"}},
                  opset_version=17, dynamo=False)
quantize_dynamic(f"{out}/model.onnx", f"{out}/model_int8.onnx", weight_type=QuantType.QInt8)
tok.backend_tokenizer.save(f"{out}/tokenizer.json")
probs = json.load(open(f"{src}/probs.json"))["E"]
sess = ort.InferenceSession(f"{out}/model_int8.onnx", providers=["CPUExecutionProvider"])
got = []
for t, _ in E:
    e = tok([t], return_tensors="np")
    lg = sess.run(None, {k: e[k].astype("int64") for k in ["input_ids", "attention_mask", "token_type_ids"]})[0][0]
    got.append(float(np.exp(lg[1]) / np.exp(lg).sum()))
got, probs = np.array(got), np.array(probs)
print("max |int8 - torch| =", np.abs(got - probs).max().round(3), " same side of 0.1:", int(((got < 0.1) == (probs < 0.1)).sum()), "/", len(E))
json.dump(got.tolist(), open(f"{out}/probs_int8.json", "w"))
