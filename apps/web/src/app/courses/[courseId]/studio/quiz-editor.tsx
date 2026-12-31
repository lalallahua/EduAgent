import { useLanguage } from "@/app/language";

export type Question = {
  id: string;
  type: string;
  stem: string;
  options: string[];
  answer?: string | string[] | null;
  rubric?: Record<string, unknown> | null;
};

export type QuizPayload = {
  questions?: Question[];
  [key: string]: unknown;
};

type QuestionKind = "single_choice" | "multiple_choice" | "short_answer";

const input = "w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm";
const button = "rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-medium disabled:opacity-40";

function questionKind(question: Question): QuestionKind {
  if (question.type === "short_answer" || !question.options.length) return "short_answer";
  return Array.isArray(question.answer) || ["multiple_choice", "multi_choice", "multiple_select"].includes(question.type)
    ? "multiple_choice"
    : "single_choice";
}

function selectedAnswers(question: Question): string[] {
  if (question.answer == null) return [];
  return Array.isArray(question.answer) ? question.answer : [question.answer];
}

function withAnswers(question: Question, answers: string[]): Question {
  return { ...question, answer: questionKind(question) === "multiple_choice" ? answers : (answers[0] ?? null) };
}

function explanation(question: Question): string {
  return typeof question.rubric?.explanation === "string" ? question.rubric.explanation : "";
}

export function validQuiz(payload: QuizPayload): boolean {
  return !!payload.questions?.length && payload.questions.every((question) => {
    const choices = question.options.map((option) => option.trim());
    return question.stem.trim() !== "" && (
      questionKind(question) === "short_answer" ||
      (choices.length >= 2 && choices.every(Boolean) && new Set(choices).size === choices.length)
    );
  });
}

export function QuizEditor({ payload, onChange }: { payload: QuizPayload; onChange?: (payload: QuizPayload) => void }) {
  const { t } = useLanguage();
  const questions = payload.questions ?? [];
  const kinds: Record<QuestionKind, string> = {
    single_choice: "Single choice", multiple_choice: "Multiple choice", short_answer: "Short answer",
  };

  function updateQuestions(next: Question[]) {
    onChange?.({ ...payload, questions: next });
  }

  return <section className="space-y-3" aria-label={t("Quiz questions")}>
    {questions.map((question, index) => {
      const kind = questionKind(question);
      const chosen = selectedAnswers(question);
      const title = t("Question {number}", { number: index + 1 });
      const update = (next: Question) => updateQuestions(questions.map((item) => item.id === question.id ? next : item));

      if (!onChange) return <article className="space-y-2 rounded-lg border border-slate-200 p-4 text-sm" key={question.id}>
        <h4 className="font-semibold">{title} · {t(kinds[kind])}</h4>
        <p className="whitespace-pre-wrap">{question.stem}</p>
        {question.options.length > 0 && <ul className="ml-5 list-disc space-y-1">
          {question.options.map((option, position) => <li key={position}>
            {option} {chosen.includes(option) && <span className="font-medium text-emerald-700">{t("Correct answer")}</span>}
          </li>)}
        </ul>}
        {!question.options.length && chosen.length > 0 && <p>{t("Correct answer")} · {chosen.join(" / ")}</p>}
        {explanation(question) && <p className="whitespace-pre-wrap rounded-md bg-slate-50 p-2">{t("Answer explanation")} · {explanation(question)}</p>}
      </article>;

      return <fieldset className="space-y-3 rounded-lg border border-slate-200 p-4" key={question.id}>
        <legend className="px-1 text-sm font-semibold">{title}</legend>
        <label className="grid gap-1 text-sm">{t("Question type")}
          <select className={input} value={kind} onChange={(event) => {
            const type = event.target.value as QuestionKind;
            const options = type === "short_answer" ? [] : question.options.length ? question.options : ["", ""];
            const answer = type === "multiple_choice" ? chosen.filter((value) => options.includes(value)) :
              (type === "short_answer" || options.includes(chosen[0]) ? chosen[0] ?? null : null);
            update({ ...question, type, options, answer });
          }}>
            {Object.entries(kinds).map(([value, text]) => <option key={value} value={value}>{t(text)}</option>)}
          </select>
        </label>
        <label className="grid gap-1 text-sm">{t("Question text")}
          <textarea className={input} rows={2} value={question.stem} onChange={(event) => update({ ...question, stem: event.target.value })} />
        </label>

        {kind === "short_answer" ? <label className="grid gap-1 text-sm">
          {t("Correct answer")}
          <input className={input} value={chosen.join(" / ")} onChange={(event) => update({
            ...question, answer: Array.isArray(question.answer)
              ? event.target.value.split(" / ") : event.target.value || null,
          })} />
        </label> : <div className="space-y-2">
          <p className="text-sm font-medium">{t(kind === "multiple_choice" ? "Select the correct answers" : "Select the correct answer")}</p>
          {question.options.map((option, position) => {
            const optionLabel = t("Option {number}", { number: position + 1 });
            const correct = chosen.includes(option) && option.trim() !== "";
            return <div className="grid grid-cols-[auto_1fr_auto] items-center gap-2" key={position}>
              <input type={kind === "multiple_choice" ? "checkbox" : "radio"} name={"correct-" + question.id}
                aria-label={t("Mark {option} as correct", { option: optionLabel })} checked={correct} disabled={!option.trim()}
                onChange={() => update(withAnswers(question, kind === "single_choice" ? [option]
                  : correct ? chosen.filter((value) => value !== option) : [...chosen, option]))} />
              <input aria-label={optionLabel} className={input} placeholder={optionLabel} value={option}
                onChange={(event) => {
                  const next = event.target.value;
                  const options = question.options.map((value, i) => i === position ? next : value);
                  update(withAnswers({ ...question, options }, chosen.map((value) => value === option ? next : value).filter(Boolean)));
                }} />
              <button type="button" className={button} disabled={question.options.length <= 2}
                onClick={() => update(withAnswers({ ...question, options: question.options.filter((_, i) => i !== position) },
                  chosen.filter((value) => value !== option)))}>{t("Remove option")}</button>
            </div>;
          })}
          <button type="button" className={button} onClick={() => update({ ...question, options: [...question.options, ""] })}>
            {t("Add option")}
          </button>
        </div>}

        <label className="grid gap-1 text-sm">{t("Answer explanation")}
          <textarea className={input} rows={3} value={explanation(question)} onChange={(event) => {
            const next = { ...question.rubric };
            if (event.target.value) next.explanation = event.target.value;
            else delete next.explanation;
            update({ ...question, rubric: Object.keys(next).length ? next : null });
          }} />
        </label>
        <button type="button" className={button} disabled={questions.length <= 1}
          onClick={() => updateQuestions(questions.filter((item) => item.id !== question.id))}>{t("Remove question")}</button>
      </fieldset>;
    })}
    {onChange && <button type="button" className={button} onClick={() => updateQuestions([...questions, {
      id: crypto.randomUUID(), type: "single_choice", stem: "", options: ["", ""], answer: null, rubric: null,
    }])}>{t("Add question")}</button>}
  </section>;
}
