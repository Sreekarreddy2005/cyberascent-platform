"""Job wrapper so model calls can run in the background with retries."""
from sqlalchemy.orm import Session

from app.gateway import (
    ArticleBudgetReached,
    ModelError,
    PromptTooLong,
    ProviderDisabled,
    SpendCapReached,
    generate,
    next_month_start,
)
from app.jobs.handlers import handler
from app.jobs.queue import Deferred, PermanentError, RetryableError
from app.models import Job


def model_failure(e: Exception) -> Exception:
    """How a job should treat a gateway refusal or failure."""
    if isinstance(e, ArticleBudgetReached | PromptTooLong | ProviderDisabled):
        return PermanentError(str(e))  # needs a person: retrying cannot help
    if isinstance(e, SpendCapReached):
        return Deferred(str(e), next_month_start())  # budget pause: resumes when the month's budget resets
    if isinstance(e, ModelError):
        return RetryableError(str(e))
    return e


@handler("model.generate")
def model_generate(db: Session, job: Job) -> dict:
    p = job.payload
    try:
        out = generate(db, p["module"], p["prompt"], system=p.get("system", ""),
                       max_tokens=p.get("max_tokens", 800))
    except (SpendCapReached, ModelError) as e:
        raise model_failure(e) from e
    return {"text": out.text, "tokens_in": out.tokens_in, "tokens_out": out.tokens_out, "model": out.model}
