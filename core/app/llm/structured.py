"""Provider-side type enforcement; domain/source/ownership checks remain mandatory."""
from anthropic import transform_schema


def strict_tool(schema, *, name=None, description=None):
    # The SDK removes unsupported grammar constraints (e.g. maxItems), retaining
    # them as descriptions. The original Pydantic schema still enforces them locally.
    wire = transform_schema(schema)
    def require_fields(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                # Explicit null/[] is different from silently omitting the plan,
                # operations or evidence. The domain defaults remain unchanged.
                node["required"] = list(node.get("properties", {}))
            for value in node.values():
                require_fields(value)
        elif isinstance(node, list):
            for value in node:
                require_fields(value)
    require_fields(wire)
    return {
        "name": name or schema.__name__,
        "description": description or schema.__doc__ or "Return the structured result",
        "input_schema": wire,
        "strict": True,
    }
