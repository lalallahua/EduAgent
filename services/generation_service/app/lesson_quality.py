"""Deterministic checks for generated material, fed back to the existing repair loop."""
import operator
import re
import unicodedata


def normalized(value):
    return re.sub(r"[\s，。！？、,!?;；]+", "", unicodedata.normalize("NFKC",value).casefold())


def check_alignment(lesson):
    titles=set()
    bodies=set()
    for slide in lesson.slides:
        key=normalized(slide.title)
        if key in titles:
            raise ValueError("Replace repeated slide title with a distinct subgoal: "+slide.title)
        titles.add(key)
        for section in slide.sections:
            body=normalized(section.body)
            if len(body)>35 and body in bodies:
                raise ValueError("Replace repeated explanation with a worked example: "+slide.title)
            bodies.add(body)
    stems=set()
    for item in [lesson,lesson.retest,lesson.transfer]:
        key=normalized(item.question)
        if key in stems:
            raise ValueError("Test a distinct example in the retest and transfer question")
        stems.add(key)
        if len(set(map(normalized,item.options)))!=len(item.options):
            raise ValueError("Replace duplicate answer choices: "+item.question)
        # Only grade standalone arithmetic expressions with entirely numeric options.
        match=re.fullmatch(r"\s*(-?\d{1,7})\s*([+×*\-])\s*(-?\d{1,7})\s*[=？? ]*",item.question)
        if match and all(re.fullmatch(r"-?\d{1,16}",s.strip()) for s in item.options):
            a,op,b=match.groups()
            expected={"+":operator.add,"-":operator.sub,"×":operator.mul,"*":operator.mul}[op](int(a),int(b))
            if int(item.options[item.correct_option])!=expected:
                raise ValueError("Correct the arithmetic answer and explanation: "+item.question)
