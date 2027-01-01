IDS = {
    "primitive.u32_compare.v1": "Compare two unsigned 32-bit integers.",
    "primitive.u32_increment.v1": "Increment an unsigned 32-bit integer without overflow.",
    "primitive.u32_multiply.v1": "Multiply two unsigned 32-bit integers without overflow.",
    "primitive.order_select_text.v1": "Select text according to a comparison order.",
}


def _check_id(node_id):
    if type(node_id) is not str or node_id not in IDS:
        raise ValueError("Unknown node ID")


def _fields(data, *names):
    if type(data) is not dict or any(type(k) is not str for k in data):
        raise ValueError("Expected a dictionary with exact string keys")
    if data.keys() != set(names):
        raise ValueError("Input fields must match exactly")


def _u32(value):
    if type(value) is not int or not 0 <= value <= 4294967295:
        raise ValueError("Expected an unsigned 32-bit integer")
    return value


def _text(value):
    if type(value) is not str or not 1 <= len(value) <= 80:
        raise ValueError("Expected a string of 1 to 80 characters")
    if value.isspace() or not value.isprintable():
        raise ValueError("Invalid text")
    return value


def describe(node_id):
    _check_id(node_id)
    return {
        "id": node_id,
        "description": IDS[node_id],
        "advisory_only": True,
        "runtime_llm_calls": 0,
    }


def run(node_id, input_dict):
    _check_id(node_id)

    if node_id == "primitive.u32_compare.v1":
        _fields(input_dict, "left", "right")
        left = _u32(input_dict["left"])
        right = _u32(input_dict["right"])
        return {"order": (left > right) - (left < right)}

    if node_id == "primitive.u32_increment.v1":
        _fields(input_dict, "value")
        value = _u32(input_dict["value"])
        return {"incremented": _u32(value + 1)}

    if node_id == "primitive.u32_multiply.v1":
        _fields(input_dict, "left", "right")
        left = _u32(input_dict["left"])
        right = _u32(input_dict["right"])
        return {"product": _u32(left * right)}

    if node_id == "primitive.order_select_text.v1":
        _fields(input_dict, "order", "lower", "equal", "higher")
        order = input_dict["order"]
        if type(order) is not int or order not in (-1, 0, 1):
            raise ValueError("Expected order -1, 0, or 1")
        choices = (
            _text(input_dict["lower"]),
            _text(input_dict["equal"]),
            _text(input_dict["higher"]),
        )
        return {"outcome": choices[order + 1]}

    raise ValueError("Unknown node ID")
