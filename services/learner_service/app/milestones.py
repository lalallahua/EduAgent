"""Advance only on evidence for the current milestone."""
RGB_STAGES = ["plan", "build"]


def progress(stages, previous=None, passed=False):
    index = stages.index(previous["position"]["milestoneId"]) if previous else 0
    completed = index + int(passed)
    done = completed == len(stages)
    state = {"status":"completed" if done else "active",
             "position":{"milestoneId":stages[min(completed,len(stages)-1)]}}
    rows = [{"id":name, "title":name, "stages":[name],
             "status":"completed" if i < completed else "active" if i == completed else "pending"}
            for i,name in enumerate(stages)]
    return {"state":state, "learning_report":{"milestones":rows, "summary":{
        "completedMilestones":completed, "totalMilestones":len(stages),
        "completedSteps":completed, "totalSteps":len(stages)}}}


def score_rgb(work, state):
    if state and state["status"] == "completed":
        return {"report":None}
    milestone = state["position"]["milestoneId"] if state else "plan"
    channels = work.channels.model_dump()
    errors = [name for name,value in {"red":255,"green":165,"blue":0}.items() if channels[name]!=value]
    checks = []
    if milestone == "plan" and not work.rationale.strip():
        errors.append("rationale")
    if milestone == "build":
        if work.rule:
            for pixel in ([255,255,0], [240,200,10], [30,20,100]):
                actual = [max(0,min(255,x+d)) for x,d in zip(pixel,work.rule.model_dump().values(),strict=True)]
                expected = [pixel[0],max(0,pixel[1]-90),pixel[2]]
                checks.append({"input":pixel,"actual":actual,"expected":expected,"passed":actual==expected})
        if not checks or not all(c["passed"] for c in checks):
            errors.append("rule")
    return {**progress(RGB_STAGES,state,not errors), "report":{
        "attempt":str(work.attempt),"milestone":milestone,"passed":not errors,"errors":errors,
        "channels":channels,"checks":checks}}
