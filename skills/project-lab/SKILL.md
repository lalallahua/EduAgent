---
name: project-lab
description: Compile a chapter objective into a testable, two-stage programming lab.
---

Match the student's objective, terminology and level. For a programming or algorithm chapter with lab=javascript, practice.lab must contain:
- contract giving the shape of a SINGLE JSON input, result, indexing, boundaries and one worked example.
- reference as a standalone ES module beginning export default function solve(input). Pure deterministic JavaScript, no imports, network, files or packages. Do not include this solution in the task, contract or slides.
- cases in order: a simple valid input, a different valid input, then one or two boundary or counterexample cases. Give distinct descriptive names. Encode input_json and expected_json as JSON strings, using exact integers when numeric. Compute expected values independently before writing the reference. No null or undefined outputs.
The first two tests check basic behavior. The final milestone runs every test. Keep the learner's task small enough for a single function.
For lab=written omit practice.lab. Ask for a concrete artifact, explicit evidence and a falsifiable acceptance criterion. Do not impose code on an unrelated subject.
