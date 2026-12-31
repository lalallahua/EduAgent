from datetime import datetime, UTC, timedelta
from types import SimpleNamespace
from services.learner_service.app.evaluation import delayed_ready, run_summary


def test_delayed_boundary():
    start=datetime.now(UTC)
    assert not delayed_ready(start,start+timedelta(hours=23,minutes=59))
    assert delayed_ready(start,start+timedelta(hours=24))


def test_delayed_feedback():
    from services.learner_service.app.study import present
    card=SimpleNamespace(id=1,content=dict(question="Q",options=["a","b"],diagnosis="why",correction="how",
                         explanation="solution",correct_option=0,delayed=True),choice=None,correct=None)
    assert not {"correction","diagnosis","correct_option","explanation"}.intersection(present(card))
    card.choice=0
    assert present(card)["explanation"]=="solution"


def test_latency_excludes_failures_and_unknown_costs():
    samples=[dict(status="success",first=t,elapsed=t+100,usage={"tokens":87},
                  calls=[{"type":"provider","cost":None}]) for t in range(1,21)]
    stats=run_summary(samples+[dict(status="failed")])
    assert stats["attempts"]==21 and stats["cost"]["n"]==0
    assert stats["first_ms"]==dict(n=20,p50=10.5,p95=19)
