"""Compile the exercise into a starter workspace. Reference code stays outside the course."""
import json

from pydantic import BaseModel, Field, model_validator


class Example(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    input_json: str
    expected_json: str


class Lab(BaseModel):
    contract: str = Field(min_length=1, max_length=900)
    reference: str = Field(min_length=1, max_length=3500)
    cases: list[Example] = Field(min_length=3, max_length=5)

    @model_validator(mode="after")
    def distinct_examples(self):
        inputs = {json.dumps(json.loads(c.input_json), sort_keys=True) for c in self.cases}
        if len(inputs) != len(self.cases) or len({c.name for c in self.cases}) != len(inputs):
            raise ValueError("Test inputs and case names must be distinct")
        return self

    def workspace(self, zh):
        tests = [{"name":c.name, "input":json.loads(c.input_json), "expected":json.loads(c.expected_json)}
                 for c in self.cases]
        names = [c.name for c in self.cases]
        stages = ["基础实现", "边界与回归"] if zh else ["Core behavior", "Boundaries and regression"]
        example = self.cases[0]
        comment = " ".join(self.contract.splitlines())
        sample = json.dumps(json.loads(example.input_json),ensure_ascii=False)
        result = json.dumps(json.loads(example.expected_json),ensure_ascii=False)
        return {"entry":"solve.mjs", "tests":tests,
                "files":{"README.md":self.contract,
                         "solve.mjs":f"// {comment}\n// {sample} → {result}\n"
                                     "export default function solve(input) {\n  // TODO\n  throw new Error(\"Not implemented\");\n}\n"},
                "stages":{stages[0]:names[:2], stages[1]:names}}


async def verify_lab(lab, workspace):
    from services.harness_runtime.app.sandbox import Configuration, execute
    config = Configuration.model_validate(workspace)
    report = await execute({config.entry:lab.reference}, config, "test", None)
    if not report["passed"]:
        bad = [r["name"] for r in report["checks"] if not r["passed"]]
        raise ValueError(f"Fix the reference or inconsistent expected results in {bad}")
    return len(report["checks"])
