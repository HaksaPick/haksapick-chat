"""Provider-only interpretation. The model classifies intent, not final policy values."""
from typing import Literal
from pydantic import Field
from app.schemas.dialogue import StrictModel, ChangeOperation, DialogueInterpretation


class ModelConditionDraft(StrictModel):
    scope: str = Field(default="notices", min_length=1, max_length=80)
    polarity: Literal["include", "exclude"]
    strength_intent: Literal["preferred", "required", "unspecified"] = Field(
        description="Strength explicitly requested for THIS condition; unspecified when not expressed.")
    text: str = Field(min_length=1, max_length=300, description="Standalone notice relevance criterion preserving stated purpose and qualifiers, including shared purpose across alternatives. Do not invent restrictions or shorten to broad keywords.")


class ModelChangeOperation(ChangeOperation):
    condition: ModelConditionDraft | None = None


class ModelInterpretation(DialogueInterpretation):
    """Never serialize this internal schema to Backend."""
    topic: Literal["academic", "out_of_scope", "uncertain"] = Field(description="academic means all university-board notice interests or lookups, including campus events, recreation, facilities and services; out_of_scope means unrelated tasks; uncertain means material intent ambiguity.")
    proposed_changes: list[ModelChangeOperation] = Field(default_factory=list, max_length=8)
