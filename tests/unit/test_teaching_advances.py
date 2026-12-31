from services.generation_service.app.graph import GeneratedSlide
from services.generation_service.app.layouts import compose_slide
from services.generation_service.app.visuals import audit, equation
from services.knowledge_service.app.services.search_service import terms, rank
from services.learner_service.app.concepts import align, ancestors
from services.learner_service.app.space import chapter_path


def test_equation_has_native_fraction_and_root():
    math, office = equation(r"\sqrt{\frac{1}{n}\sum_{i=1}^{n} x_i^2}")
    assert "<mfrac>" in math and "<msqrt>" in math
    assert "<m:f>" in office and "<m:rad>" in office and "<m:oMath" in office


def test_branching_and_combined_chart_caption():
    slide = GeneratedSlide(title="Split", layout="architecture", links=[(0,1),(0,2),(1,3),(2,3)],
                           sections=[dict(heading=k,body="Details") for k in "ABCD"])
    elements, bg = compose_slide(slide,{})
    assert bg.upper()=="#FFFFFF"
    assert len([x for x in elements if x.get("connector")])==4
    assert audit(elements)["score"]==100
    chart = GeneratedSlide(title="Squared errors",layout="chart",sections=[
        dict(heading="A",body="First",value=4),dict(heading="B",body="Second",value=16),
        dict(heading="Compare",body="Four times as large")])
    elements,_ = compose_slide(chart,{})
    assert sum(x.get("chartRole")=="bar" for x in elements)==2
    assert "Four times" in elements[-1]["text"]


def test_layout_flags_low_contrast_and_overlapping_text():
    item = dict(x=900,y=480,width=80,height=40,text="Text "*20,fontSize=14,color="#FFFFEE")
    report=audit([item,item])
    assert {e["issue"] for e in report["issues"]}=={"outside","contrast","small_text","overlap","overflow"}


def test_numeric_identifiers_keep_sign_and_decimal_position():
    assert "0,-0.5" in terms("P（0， −0.5）")
    rows=[dict(text=s,distance=.1,similarity=.9) for s in ["(0.5,0)", "(0,0.5)"]]
    assert rank("(0, 0.5)",rows)[0]==rows[1]


def test_prerequisite_depth_and_weakness_priority():
    chapters=[dict(key=k,available=True,prerequisites=d) for k,d in zip("abcd",[[],[1],[2],[]])]
    nodes,target=chapter_path(chapters,{"a":dict(mastery=.9,recent_errors=[]),"d":dict(mastery=.4,recent_errors=["mistake"])})
    assert ancestors(nodes,nodes[2])==[(1,2),(2,1)]
    assert target==4 and nodes[1]["ready"] and not nodes[2]["ready"]


def test_alignment_does_not_merge_conflicting_identifiers():
    def course(k,skill,errors):
        return dict(id=k,course=k,title=k,nodes=[dict(number=1,skills=[skill],title=skill,
            mastered=False,ready=True,available=True,priority=1,errors=errors,needs=[])])
    a,b,c=course("a","均方误差 MSE",1),course("b","MSE 均方误差",0),course("c","均方根误差 RMSE",0)
    result=align([a,b,c],[("均方误差 MSE","MSE 均方误差",.97),("均方误差 MSE","均方根误差 RMSE",.94)])
    assert a["nodes"][0]["alternative"]["version"]=="b"
    assert all(len(x["refs"])<=2 for x in result)
    assert any(x["related"] for x in result)
