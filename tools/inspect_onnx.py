"""Summarize a trusted local .onnx file without reading external tensors or running a graph."""

import argparse
import json
from collections import Counter
from pathlib import Path

import onnx
from google.protobuf.message import DecodeError

from game_clip_master.media import local_path


def describe(value):
    if not value.type.HasField("tensor_type"):
        return {"name": value.name, "type": value.type.WhichOneof("value")}
    tensor = value.type.tensor_type
    shape = (
        [
            getattr(dim, dim.WhichOneof("value")) if dim.WhichOneof("value") else None
            for dim in tensor.shape.dim
        ]
        if tensor.HasField("shape")
        else None
    )
    return {
        "name": value.name,
        "dtype": onnx.TensorProto.DataType.Name(tensor.elem_type),
        "shape": shape,
    }


def inspect(path):
    path = local_path(local_path(path).resolve())
    if path.suffix.lower() != ".onnx" or not path.is_file():
        raise ValueError("Supply a local .onnx file")
    model = onnx.load(str(path), load_external_data=False)
    graph = model.graph
    metadata = {}
    for item in model.metadata_props:
        metadata[item.key] = item.value
    return {
        "name": graph.name,
        "ir_version": model.ir_version,
        "producer": model.producer_name,
        "producer_version": model.producer_version,
        "opsets": {o.domain or "ai.onnx": o.version for o in model.opset_import},
        "inputs": [describe(x) for x in graph.input],
        "outputs": [describe(x) for x in graph.output],
        "operators": dict(Counter(n.op_type for n in graph.node)),
        "initializers": len(graph.initializer),
        "external_tensors": [
            x.name for x in graph.initializer if x.data_location == onnx.TensorProto.EXTERNAL
        ],
        "metadata": metadata,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        result = json.dumps(inspect(args.model), indent=2)
        if args.output:
            if args.output.suffix.lower() != ".json":
                raise ValueError("Use a new .json report")
            with local_path(args.output).open("x", encoding="utf-8") as output:
                output.write(result + "\n")
        else:
            print(result)
    except (ValueError, OSError, DecodeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
