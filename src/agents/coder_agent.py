import json

from langchain_openai import ChatOpenAI

from ..schemas import CodeArtifact, QAReport, SpecArtifact


def write_code(
    model: ChatOpenAI,
    spec: SpecArtifact,
    iteration: int,
    previous_code: CodeArtifact | None = None,
    latest_qa: QAReport | None = None,
    *,
    acceptance_reference: str | None = None,
) -> CodeArtifact:
    context = {"spec": spec.model_dump()}
    if previous_code is not None and latest_qa is not None:
        context["previous_code"] = previous_code.model_dump()
        context["latest_qa"] = latest_qa.model_dump()

    writer = model.with_structured_output(
        CodeArtifact, method="json_schema", strict=True
    )
    instructions = (
        "Write complete raw Python 3.11 source (no Markdown) for "
        "solution.py and test_solution.py. In test_solution.py, explicitly import "
        "every implementation symbol used by bare name (for example, "
        "from solution import TokenBucket), or use qualified names such as "
        "solution.TokenBucket after import solution. Use pytest to check the spec, "
        "including edge cases. Use only the standard library and pytest. Keep both "
        "files self-contained and do not use network, credentials, or subprocesses. "
        "In timing tests, use the specified injectable fake clock, never a real "
        "clock or sleeps. On revision, fix NameError and import errors from the "
        "latest QA before changing behavior or assertions. Use the latest QA to "
        "reconcile both the implementation and test expectations with the spec. "
        "Correct contradictory assertions or unit mismatches while preserving "
        "acceptance coverage. "
        f"The current iteration is {iteration}."
    )
    if acceptance_reference is not None:
        instructions += (
            "\n\nFor the built-in Token Bucket, preserve try_consume(tokens=1) and "
            "accumulate fractional refill credit across calls, including failed "
            "consumption attempts. Match the clock setup and expectations in "
            "this fixed pytest suite on every attempt. Keep your generated "
            "test_solution.py; QA runs its fixed suite alongside it.\n\n"
            + acceptance_reference
        )
    result = writer.invoke([
        ("system", instructions),
        ("human", json.dumps(context)),
    ])
    artifact = CodeArtifact.model_validate(result)
    return artifact.model_copy(update={"iteration": iteration})
