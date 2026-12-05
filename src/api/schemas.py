
# Import datetime to represent when a transcript message was created.
from datetime import datetime

# Import Literal to restrict message roles to predefined values.
from typing import Literal

# Import BaseModel and Field for structured data validation.
from pydantic import BaseModel, Field


# Define the structure of one message in a voice-call transcript.
class TranscriptMessage(BaseModel):

    # Identify who produced the message.
    role: Literal["user", "assistant", "system", "tool"]

    # Store the actual transcript text.
    content: str = Field(min_length=1)

    # Store the message timestamp when available.
    timestamp: datetime | None = None


# Define the structure of a complete call submitted for auditing.
class CallAuditRequest(BaseModel):

    # Unique identifier for the voice call.
    call_id: str = Field(min_length=1)

    # Identifier of the voice agent involved in the call.
    agent_id: str = Field(min_length=1)

    # Identify the policy version used to audit this call.
    policy_version: str = Field(min_length=1)

    # Store the transcript and require at least one message.
    transcript: list[TranscriptMessage] = Field(min_length=1)

    # Store additional call information without imposing a fixed structure.
    call_metadata: dict = Field(default_factory=dict)
