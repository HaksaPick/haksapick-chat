"""Provider-only interpretation. The model classifies intent, not final policy values."""
from typing import Literal
from pydantic import Field
from app.schemas.dialogue import StrictModel, ChangeOperation, DialogueInterpretation


class ModelConditionDraft(StrictModel):
    scope: str = Field(default="notices", min_length=1, max_length=80)
    polarity: Literal["include", "exclude"]
    strength_intent: Literal["preferred", "required", "unspecified"] = Field(
        description="Strength explicitly requested for THIS condition; unspecified when not expressed.")
    text: str = Field(min_length=1, max_length=300)


class ModelChangeOperation(ChangeOperation):
    condition: ModelConditionDraft | None = None


class ModelInterpretation(DialogueInterpretation):
    """Never serialize this internal schema to Backend."""
    topic: Literal["academic", "out_of_scope", "uncertain"]
    proposed_changes: list[ModelChangeOperation] = Field(default_factory=list, max_length=8)
