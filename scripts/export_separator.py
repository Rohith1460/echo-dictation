"""Fetch the Conv-TasNet separation weights (torchaudio, 19 MB) and export them to ONNX,
so the app can separate overlapping voices without PyTorch at run time. Usage: python scripts/export_separator.py"""
from pathlib import Path
import numpy as np, torch, torchaudio, onnxruntime as ort

OUT = Path(__file__).resolve().parent.parent / "models" / "audio" / "separator.onnx"
torch.hub.set_dir(str(OUT.parent.parent / "torch" / "hub"))
model = torchaudio.pipelines.CONVTASNET_BASE_LIBRI2MIX.get_model().eval()
x = torch.randn(1, 1, 8000 * 4)
torch.onnx.export(model, x, str(OUT), input_names=["mix"], output_names=["sources"],
                  dynamic_axes={"mix": {2: "n"}, "sources": {2: "n"}}, opset_version=17, dynamo=False)
sess = ort.InferenceSession(str(OUT), providers=["CPUExecutionProvider"])
for n in (8000, 12344, 80008):          # the app pads to a multiple of 8
    y = torch.randn(1, 1, n)
    with torch.inference_mode():
        a = model(y).numpy()
    b = sess.run(None, {"mix": y.numpy()})[0]
    print(n, a.shape, b.shape, "max diff", float(np.abs(a[..., :b.shape[-1]] - b[..., :a.shape[-1]]).max()))
print("wrote", OUT, OUT.stat().st_size // 1_000_000, "MB")
