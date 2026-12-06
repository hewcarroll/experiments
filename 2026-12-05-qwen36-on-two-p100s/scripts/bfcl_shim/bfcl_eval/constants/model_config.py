# Shim: ast_checker.py only reads MODEL_CONFIG_MAPPING[name].underscore_to_dot.
# Our tools are sent with "." replaced by "_" (as BFCL's OpenAI function-calling
# handlers do), so every model here is graded with underscore_to_dot = True.
class _Cfg:
    underscore_to_dot = True


class _Map(dict):
    def __missing__(self, key):
        return _Cfg()


MODEL_CONFIG_MAPPING = _Map()
