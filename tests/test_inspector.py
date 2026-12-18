from onnx import TensorProto, helper

from tools.inspect_onnx import inspect


def test_inspect_metadata_and_skip_missing_external_data(tmp_path):
    x = helper.make_tensor_value_info("x", TensorProto.FLOAT, ["batch", 0, None])
    y = helper.make_tensor_value_info("y", TensorProto.FLOAT, ["batch", 0, None])
    weights = TensorProto(
        name="outside", data_type=TensorProto.FLOAT, dims=[1], data_location=TensorProto.EXTERNAL
    )
    weights.external_data.add(key="location", value="missing.bin")
    graph = helper.make_graph(
        [helper.make_node("Identity", ["x"], ["y"])], "demo", [x], [y], initializer=[weights]
    )
    model = helper.make_model(graph)
    helper.set_model_props(model, {"label": "clip", "description": "synthetic"})
    source = tmp_path / "test.onnx"
    source.write_bytes(model.SerializeToString())
    result = inspect(source)
    assert result["metadata"] == {"label": "clip", "description": "synthetic"}
    assert result["inputs"][0]["shape"] == ["batch", 0, None]
    assert result["operators"] == {"Identity": 1}
    assert result["external_tensors"] == ["outside"]
    assert not (tmp_path / "missing.bin").exists()
