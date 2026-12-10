import scenarios from "@/fixtures/demo-scenarios.json";

// Demo branch: the home screen shows each scenario's first question; after an answer, the scenario's next question.
export const EXAMPLES: readonly string[] = scenarios.map((turns) => turns[0]);

export function nextQuestion(question: string): string | null {
  const turns = scenarios.find((s) => s.includes(question.trim()));
  return turns?.[turns.indexOf(question.trim()) + 1] ?? null;
}
