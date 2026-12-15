from pydantic import BaseModel, ConfigDict, Field, StrictBool

class ReportSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    student_enabled: StrictBool = True
    admin_enabled: StrictBool = True
    strengths: StrictBool = True
    learning_gaps: StrictBool = True
    question_references: StrictBool = True
    marks_recovery: StrictBool = True
    student_peer_charts: StrictBool = False
    student_batch_average: StrictBool = False
    student_routine_rank: StrictBool = False
    student_mock_rank: StrictBool = True
    student_mock_percentile: StrictBool = True
    admin_peer_charts: StrictBool = True
    peer_recommendations: StrictBool = True
    difficulty: StrictBool = True
    historical_progress: StrictBool = True
    personal_targets: StrictBool = True
    chapter_heatmap: StrictBool = True
    strength_accuracy: float = Field(90, ge=0, le=100)
    strength_coverage: float = Field(80, ge=0, le=100)
    strength_min_questions: int = Field(4, ge=1)
    peer_min_students: int = Field(10, ge=2)
    history_tests: int = Field(5, ge=1, le=100)

def recovery(right, wrong, skipped, invalid, correct_marks, wrong_marks, skipped_marks):
    return round((wrong + invalid) * (correct_marks - wrong_marks) + skipped * (correct_marks - skipped_marks), 2)
