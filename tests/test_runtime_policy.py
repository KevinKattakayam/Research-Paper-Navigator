"""The V2 runtime dependency closure is free of model runtimes and weights."""

from importlib.metadata import distributions
from pathlib import Path

FORBIDDEN_PACKAGES = {
    "ollama", "torch", "torchvision", "tensorflow", "transformers", "sentence-transformers",
    "onnxruntime", "onnxruntime-gpu", "pymupdf-layout", "pymupdf4llm", "vllm", "llama-cpp-python",
}
FORBIDDEN_ARTIFACTS = {".onnx", ".gguf", ".safetensors", ".tflite", ".pt", ".pth.tar"}


def test_default_runtime_dependency_artifacts():
    installed = {package.metadata["Name"].lower().replace("_", "-"): package for package in distributions()}
    runtime = {line.split("==", 1)[0] for line in Path("requirements.lock").read_text().splitlines()
               if line and not line.startswith("#")}
    assert not FORBIDDEN_PACKAGES.intersection(runtime)
    for name in runtime:
        assert name in installed
        assert not [path for path in installed[name].files or () if path.suffix.lower() in FORBIDDEN_ARTIFACTS], name
