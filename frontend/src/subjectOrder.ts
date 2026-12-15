/** Preferred subject sequences for NEET and IIT-JEE style papers. */
const NEET = ["Physics", "Chemistry", "Botany", "Zoology", "Biology"];
const JEE = ["Physics", "Chemistry", "Mathematics"];

function rank(name: string, order: string[]) {
  const index = order.findIndex((entry) => entry.localeCompare(name, undefined, { sensitivity: "accent" }) === 0);
  return index < 0 ? 1000 : index;
}

export function preferredSubjectOrder(names: Iterable<string>): string[] {
  const list = [...names];
  const usesNeet = list.some((name) => /^(botany|zoology|biology)$/i.test(name.trim()));
  const usesJee = list.some((name) => /^(mathematics|maths?)$/i.test(name.trim()));
  return usesNeet || !usesJee ? NEET : JEE;
}

export function sortSubjectNames(names: Iterable<string>): string[] {
  const unique = [...new Set([...names].map((name) => name.trim()).filter(Boolean))];
  const order = preferredSubjectOrder(unique);
  return unique.sort((a, b) => {
    const delta = rank(a, order) - rank(b, order);
    return delta || a.localeCompare(b, undefined, { sensitivity: "base" });
  });
}

export function sortBySubjectName<T>(rows: T[], nameOf: (row: T) => string): T[] {
  const order = sortSubjectNames(rows.map(nameOf));
  const index = new Map(order.map((name, i) => [name.toLowerCase(), i]));
  return [...rows].sort((a, b) => {
    const left = nameOf(a);
    const right = nameOf(b);
    const delta = (index.get(left.toLowerCase()) ?? 1000) - (index.get(right.toLowerCase()) ?? 1000);
    return delta || left.localeCompare(right, undefined, { sensitivity: "base" });
  });
}
