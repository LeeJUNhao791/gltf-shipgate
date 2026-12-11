"""Public, path-free errors at input/output boundaries."""

MESSAGES = {
    "E_ARGUMENT": "Expected check ASSET --contract CONTRACT.json [--out NEW_DIR] [--repair-plan].",
    "E_CONTRACT": "Contract is unreadable, invalid, or outside schema version 1.",
    "E_ASSET": "Asset is unreadable or malformed.",
    "E_UNSUPPORTED": "Asset is outside the static embedded uncompressed GLB 2.0 profile.",
    "E_UNSAFE_PATH": "Symlink, reparse point, or unsafe external resource refused.",
    "E_INCONSISTENT": "Parser counts or input fingerprints disagree; measurements withheld.",
    "E_OUTPUT_EXISTS": "Output path already exists; choose a new directory.",
    "E_OUTPUT_IO": "Cannot create the report directory or write its files.",
}


class GateError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(MESSAGES[code])
