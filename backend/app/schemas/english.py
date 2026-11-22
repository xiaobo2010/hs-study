from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.common import APIModel, QuestionText

DEFAULT_WORD_BOOK = "gaokao-3500"
WORD_BOOKS = {DEFAULT_WORD_BOOK: "高考考纲 3500 词"}


class WordOut(APIModel):
    id: str
    word: str
    phonetic: str | None = None
    pos: str | None = None
    meaning: str
    example: str | None = None
    example_zh: str | None = None
    collocation: str | None = None
    is_new: bool = False


class WordBookOut(APIModel):
    id: str
    name: str
    word_count: int
    current: bool


class WordBookUpdateIn(APIModel):
    book_id: str
    daily_new_words: int | None = Field(default=None, ge=0)


class WordBookUpdateOut(APIModel):
    book_id: str
    daily_new_words: int | None = None


class WordAttemptIn(APIModel):
    word_id: int
    correct: bool
    stage: Literal["recognize", "recall", "spell"] | None = None
    duration_s: int | None = Field(default=None, ge=0, le=3600)
    rating: int | None = None


class WordAttemptOut(APIModel):
    word_id: int
    due_at: datetime | None = None
    state: Literal["new", "learning", "review"]
    lapses: int


class ChoiceQuestionOut(APIModel):
    id: str
    stem: str
    options: list[str]
    answer: int
    explanation: str


class GrammarBlankOut(APIModel):
    id: str
    sentence: str
    answer: str
    given: bool
    explanation: str


class ClozeQuestionOut(APIModel):
    options: list[str]
    answer: int
    explanation: str


class ClozeSetOut(APIModel):
    passage: str
    questions: list[ClozeQuestionOut]


class ReadingSetOut(APIModel):
    passage: str
    questions: list[ChoiceQuestionOut]


class GrammarClozeBlankOut(APIModel):
    no: int
    given: str | None = None
    answer: str
    point: str
    explanation: str = ""


class GrammarClozeSetOut(APIModel):
    passage: str
    blanks: list[GrammarClozeBlankOut]


class PracticeSetOut(APIModel):
    vocab: list[ChoiceQuestionOut]
    grammar: list[GrammarBlankOut]
    grammar_cloze: GrammarClozeSetOut
    cloze: ClozeSetOut
    reading: ReadingSetOut


class EnglishPracticeGenerateIn(APIModel):
    type: Literal["grammar_cloze", "reading_cloze"]
    topic: str | None = None
    difficulty: str | None = None


class PracticeSubmitIn(APIModel):
    answers: dict


class PracticeSubmitDetail(APIModel):
    id: str
    correct: bool
    expected: int | str | None = None
    error_type: str | None = None


class PracticeSubmitOut(APIModel):
    score: int
    total: int
    details: list[PracticeSubmitDetail]
    recommended_next: Literal["repractice", "words"] | None = None


class WritingFrameworkStepOut(APIModel):
    label: str
    answer: str


class WritingTaskOut(APIModel):
    id: str
    type: str
    title: str
    intro_zh: str
    material: str
    framework: list[WritingFrameworkStepOut] = []


class WritingFrameworkReviewIn(APIModel):
    task_type: str
    task_material: QuestionText | None = None
    framework: dict | None = None


class WritingSubmitIn(APIModel):
    task_type: str
    task_material: QuestionText | None = None
    title: str | None = None
    text: str
