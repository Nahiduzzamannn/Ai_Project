from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

QType = Literal["mcq", "true_false", "short", "broad", "cq"]
CQ_LABELS = "কখগঘঙচ"
MIN_CQ_PARTS, MAX_CQ_PARTS = 2, len(CQ_LABELS)


class CQPart(BaseModel):
    """One sub-question of a creative question."""

    model_config = ConfigDict(str_strip_whitespace=True)

    label: str = Field("", max_length=10)
    text: str = Field(..., min_length=1)
    marks: float = Field(..., gt=0)
    answer: Optional[str] = None


class QuestionBase(BaseModel):
    text: str = Field(..., min_length=1)
    qtype: QType = "short"
    options: Optional[list[str]] = None
    answer: Optional[str] = None
    parts: Optional[list[CQPart]] = None  # creative questions only
    marks: float = Field(1.0, gt=0)
    difficulty: str = "medium"
    topic: Optional[str] = None
    document_id: Optional[int] = None
    chapter_id: Optional[int] = None

    @model_validator(mode="after")
    def check_options(self):
        if self.options is not None:
            self.options = [o.strip() for o in self.options if o and o.strip()]
        if self.qtype == "mcq" and (not self.options or len(self.options) < 2):
            raise ValueError("MCQ questions need at least 2 options")
        if self.qtype == "true_false":
            self.options = ["True", "False"]
        if self.qtype in ("short", "broad", "cq"):
            self.options = None
        if self.qtype != "cq":
            self.parts = None
            return self
        if not self.parts or not MIN_CQ_PARTS <= len(self.parts) <= MAX_CQ_PARTS:
            raise ValueError(f"A creative question needs {MIN_CQ_PARTS} to {MAX_CQ_PARTS} parts")
        for label, part in zip(CQ_LABELS, self.parts):
            part.label = part.label or label
        # The question is worth what its parts add up to; answers live on the parts
        self.marks = sum(part.marks for part in self.parts)
        self.answer = None
        return self


class QuestionCreate(QuestionBase):
    source: Literal["manual", "upload", "ai", "ocr"] = "manual"
    ocr_import_id: Optional[int] = None


class QuestionUpdate(QuestionBase):
    pass


class QuestionOut(QuestionBase):
    id: int
    source: str
    ocr_import_id: Optional[int] = None
    created_at: datetime

    class Config:
        from_attributes = True

    # Stored rows are trusted; skip create-time validation when reading them
    @model_validator(mode="after")
    def check_options(self):
        return self


class QuestionList(BaseModel):
    total: int
    items: list[QuestionOut]


class PaperRequest(BaseModel):
    title: str = "Question Paper"
    subtitle: Optional[str] = None
    duration: Optional[str] = None
    instructions: Optional[str] = None

    # Either pick exact questions...
    question_ids: Optional[list[int]] = None
    # ...or pick randomly from the bank by count per type, with optional filters
    num_mcq: int = Field(0, ge=0)
    num_true_false: int = Field(0, ge=0)
    num_short: int = Field(0, ge=0)
    num_broad: int = Field(0, ge=0)
    num_cq: int = Field(0, ge=0)
    # "Answer any N" of the creative questions; full marks then count only N of them
    cq_answer_count: Optional[int] = Field(None, ge=1)
    topic: Optional[str] = None
    difficulty: Optional[str] = None
    document_id: Optional[int] = None
    chapter_id: Optional[int] = None

    num_sets: int = Field(1, ge=1, le=26)
    shuffle_questions: bool = True
    shuffle_options: bool = True
    include_answer_key: bool = True
    seed: Optional[int] = None
