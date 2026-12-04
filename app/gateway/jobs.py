"""Job wrapper so model calls can run in the background with retries."""
from sqlalchemy.orm import Session

from app.gateway import ModelError, SpendCapReached, generate
from app.jobs.handlers import handler
from app.jobs.queue import PermanentError, RetryableError
from app.models import Job


@handler("model.generate")
def model_generate(db: Session, job: Job) -> dict:
    p = job.payload
    try:
        out = generate(db, p["module"], p["prompt"], system=p.get("system", ""),
                       max_tokens=p.get("max_tokens", 800))
    except SpendCapReached as e:
        raise PermanentError(str(e)) from e
    except ModelError as e:
        raise RetryableError(str(e)) from e
    return {"text": out.text, "tokens_in": out.tokens_in, "tokens_out": out.tokens_out, "model": out.model}
