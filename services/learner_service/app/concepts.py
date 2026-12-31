"""Visible concept occurrences, semantic alignment and prerequisite traversal."""
from collections import defaultdict
import re
import unicodedata
from services.knowledge_service.app.services.semantic import semantic_pairs


def key(label):
    return " ".join(unicodedata.normalize("NFKC",label).casefold().split())


def aliases(label):
    value=unicodedata.normalize("NFKC",label).strip()
    yield value
    pair=re.fullmatch(r"(.+?)\s*\(([^)]+)\)",value)
    if pair:
        yield from (v.strip() for v in pair.groups())
    yield from re.findall(r"(?<![a-zA-Z0-9])[A-Z][A-Z0-9]{1,9}(?![a-zA-Z0-9])",value)


def ancestors(nodes, node):
    stack=[(v,1) for v in node["needs"]]
    depth={}
    while stack:
        number,d=stack.pop()
        if depth.get(number,d+1)<=d:
            continue
        depth[number]=d
        stack.extend((v,d+1) for v in nodes[number-1]["needs"])
    return sorted(depth.items(),key=lambda pair:(-pair[1],pair[0]))


def align(paths, pairs):
    groups=defaultdict(list)
    titles={}
    by_ref={}
    for path in paths:
        for node in path["nodes"]:
            ref=(str(path["id"]),node["number"])
            by_ref[ref]=(path,node)
            for source in dict.fromkeys([*node["skills"],node["title"]]):
                for label in aliases(source):
                    k=key(label)
                    titles.setdefault(k,label)
                    groups[k].append((ref,source))
    parent={k:k for k in groups}
    def root(k):
        while parent[k]!=k:
            k=parent[k]
        return k
    near=defaultdict(list)
    for left,right,score in pairs:
        a,b=key(left),key(right)
        if a==b:
            continue
        # Do not merge different numeric constraints or distinct short identifiers.
        numbers=lambda x: re.findall(r"\d+",x)
        ids=[set(re.findall(r"\b[A-Z][A-Z0-9]{1,9}\b",v,re.ASCII)) for v in (left,right)]
        mismatch=(numbers(a)!=numbers(b) or all(re.fullmatch("[a-z]{2,5}",x) for x in (a,b))
                  or all(ids) and ids[0].isdisjoint(ids[1]))
        if score>=.90 and not mismatch and root(a)==a and root(b)==b:
            parent[b]=a
        else:
            near[a].append((b,score))
            near[b].append((a,score))
    aligned=defaultdict(dict)
    for k,refs in groups.items():
        for ref,source in refs:
            aligned[root(k)].setdefault(ref,source)
    concepts=[]
    for k,refs in aligned.items():
        members=[v for v in groups if root(v)==k]
        related={root(t):s for member in members for t,s in near[member] if root(t)!=k}
        links=[]
        for ref,source in refs.items():
            path,node=by_ref[ref]
            before=ancestors(path["nodes"],node)
            links.append(dict(version=ref[0],number=ref[1],source=source,
                              before=[dict(number=i,depth=d) for i,d in before]))
            if node["mastered"] or not node["ready"] or not node["available"]:
                continue
            for other in refs:
                alt,target=by_ref[other]
                if path["course"]==alt["course"] or not target["available"] or not target["ready"]:
                    continue
                if target["mastered"]:
                    node["prior_course"]=alt["title"]
                elif node["errors"] and not target["errors"]:
                    node.setdefault("alternative",dict(version=other[0],chapter=other[1],title=alt["title"]))
        concepts.append(dict(key=k,title=titles[k],aliases=[titles[v] for v in members],refs=links,
            related=[{"key":t,"title":titles[t],"similarity":s} for t,s in sorted(related.items(),key=lambda i:-i[1])[:4]]))
    for path in paths:
        candidates=[n for n in path["nodes"] if n["available"] and n["ready"] and not n["mastered"]]
        if candidates:
            pick=max(candidates,key=lambda n:(n["priority"]+.18*bool(n.get("prior_course")),-n["number"]))
            path["next"]=pick["number"]
    return concepts


async def build_map(actor, paths):
    latest=list({str(p["course"]):p for p in reversed(paths)}.values())[::-1]
    labels=list(dict.fromkeys(label for p in latest for n in p["nodes"] for label in n["skills"] if label.strip()))
    pairs=await semantic_pairs(actor,labels)
    return {"paths":paths,"concepts":align(latest,pairs)}
