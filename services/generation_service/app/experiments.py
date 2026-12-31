"""Finite interactive labs. The student predicts one transition."""
import re
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, Field


class Experiment(BaseModel):
    mode: Literal["sum", "binary", "maximum", "sort", "linear", "quadratic", "motion", "ohm", "energy"]
    coefficient: int = Field(default=2,ge=1,le=8)
    intercept: int = Field(default=0,ge=-50,le=50)
    values: list[Annotated[int, Field(ge=1, le=99)]] = Field(min_length=5, max_length=10)


# Formula family, x, slider, y. The server computes all allowed states and grades from the same table.
CURVES = {
    "linear": ("一次函数","Linear function","y = kx + b","x","k","y"),
    "quadratic": ("二次函数","Quadratic function","y = kx² + b","x","k","y"),
    "motion": ("匀速直线运动","Uniform motion","s = vt","t (s)","v (m/s)","s (m)"),
    "ohm": ("欧姆定律","Ohm's law","U = IR","I (A)","R (Ω)","U (V)"),
    "energy": ("动能与速度","Kinetic energy","E = mv² / 2","v (m/s)","m (kg)","E (J)")
}


def curve(spec,zh):
    cn,en,formula,x,k,y = CURVES[spec.mode]
    b = spec.intercept if spec.mode in ("linear","quadratic") else 0
    xs = sorted(set(spec.values))
    if len(xs)<5:
        xs = [1,2,3,4,5,6]
    def value(a,t):
        if spec.mode=="energy":
            return a*t*t/2
        return a*(t*t if spec.mode=="quadratic" else t)+b
    return (cn if zh else en),dict(activity="trace_lab",mode=spec.mode,values=xs,
        curve={"formula":formula,"x":x,"parameter":k,"y":y,"initial":spec.coefficient,"b":b,
               "series":[[value(a,t) for t in xs] for a in range(1,9)]},
        frames=[{"i":i,"value":value(spec.coefficient,t)} for i,t in enumerate(xs)])


def select_frames(contract,parameter):
    if "curve" not in contract:
        return contract["frames"]
    return [{"i":i,"value":v} for i,v in enumerate(contract["curve"]["series"][parameter-1])]


def frames(mode, values):
    values = values.copy()
    if mode == "binary":
        left, right = 0, len(values)-1
        while left <= right:
            i = (left+right)//2
            yield dict(i=i, left=left, right=right, value=values[i], values=values)
            if values[i] == values[-2]:
                break
            if values[i] < values[-2]:
                left = i+1
            else:
                right = i-1
    elif mode == "sort":
        for end in range(len(values)-1,0,-1):
            for i in range(end):
                values[i],values[i+1] = sorted(values[i:i+2])
                yield dict(i=i+1,value=values[i+1],values=values.copy())
    else:
        value = 0
        for i,item in enumerate(values):
            value = value+item if mode == "sum" else max(value,item)
            yield dict(i=i,value=value,values=values)


def experiment_scene(spec, chapter, title, order, zh):
    if spec is None:
        for pattern, mode in [(r"欧姆定律|ohm.s law","ohm"),(r"匀速直线运动|uniform motion","motion"),
                              (r"动能与速度|kinetic energy","energy"),(r"一次函数|linear function","linear"),
                              (r"二次函数|quadratic function","quadratic"),(r"二分查找|binary search","binary"), (r"数组求和|累加|array sum|sum of an array","sum"),
                              (r"冒泡|bubble sort","sort"), (r"最大值|maximum of","maximum")]:
            if re.search(pattern, title, re.I):
                spec = Experiment(mode=mode,values=[7,3,12,9,4,18,6,14])
                break
    if not spec:
        return
    if spec.mode in CURVES:
        label,contract=curve(spec,zh)
        return {"id":str(uuid4()),"chapter_id":chapter,"order_no":order,"type":"interactive","title":label,
                "payload":{"html":f"<p>{label}</p>","state_contract":contract,"initial_state":{"step":0}}}
    values = spec.values
    if spec.mode == "binary":
        values = sorted(set(values))
        if len(values) < 5:
            values = [3,7,10,14,19,24,31,42]
    label = {"sum":("累加器","Running sum"),"binary":("二分查找","Binary search"),
             "maximum":("滚动最大值","Running maximum"),"sort":("冒泡排序","Bubble sort")}[spec.mode][not zh]
    return {"id":str(uuid4()),"chapter_id":chapter,"order_no":order,"type":"interactive","title":label,
            "payload":{"html":f"<p>{label}</p>","state_contract":{"activity":"trace_lab","mode":spec.mode,
                        "values":values,"frames":list(frames(spec.mode,values))},"initial_state":{"step":0}}}


def grade_lab(contract, attempt):
    parameter = attempt.get("parameter",contract.get("curve",{}).get("initial",1))
    if type(parameter) is not int or not 1<=parameter<=8:
        return False
    seq = select_frames(contract,parameter)
    step = attempt.get("step")
    return (type(step) is int and 0 <= step < len(seq) and type(attempt.get("prediction")) in (int,float)
            and attempt["prediction"] == seq[step]["value"])
