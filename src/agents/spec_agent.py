from langchain_openai import ChatOpenAI

from ..schemas import SpecArtifact


def write_spec(model: ChatOpenAI, feature_request: str) -> SpecArtifact:
    writer = model.with_structured_output(
        SpecArtifact, method="json_schema", strict=True
    )
    result = writer.invoke([
        ("system", "Turn the feature request into a Python 3.11 specification. "
         "Describe public interfaces, observable acceptance criteria, and "
         "testable normal cases and edge cases. Keep the scope to the request. "
         "Preserve explicit numeric requirements, units, and expected results. "
         "Check derived expectations against the stated starting state, elapsed "
         "time (in the correct units), rate, and capacity before adding them."),
        ("human", feature_request),
    ])
    return SpecArtifact.model_validate(result)
