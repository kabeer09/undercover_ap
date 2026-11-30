import type { ReactNode } from "react";
import { Link } from "react-router";

// Answers arrive as markdown. A small renderer shows paragraphs, lists, headings,
// tables, inline code and links without a dependency or raw HTML. Claim ids link
// to the claim page.

const INLINE =
  /\[([^\]]{1,80})\]\(([^)]{1,120})\)|(CLM-\d{1,6})|(\*\*[^*]{1,200}\*\*)|(`[^`]{1,200}`)/g;
const HEADINGS = ["h3", "h4", "h5", "h6"] as const;

function inline(text: string): ReactNode[] {
  const parts: ReactNode[] = [];
  let last = 0;
  let match: RegExpExecArray | null;
  INLINE.lastIndex = 0;
  while ((match = INLINE.exec(text)) !== null) {
    if (match.index > last) parts.push(text.slice(last, match.index));
    if (match[1]) {
      parts.push(
        <a key={match.index} href={match[2]} target="_blank" rel="noreferrer">
          {match[1]}
        </a>,
      );
    } else if (match[3]) {
      parts.push(
        <Link key={match.index} to={`/claims/${match[3]}`}>
          {match[3]}
        </Link>,
      );
    } else if (match[4]) {
      parts.push(<strong key={match.index}>{match[4].slice(2, -2)}</strong>);
    } else if (match[5]) {
      parts.push(<code key={match.index}>{match[5].slice(1, -1)}</code>);
    }
    last = match.index + match[0].length;
  }
  parts.push(text.slice(last));
  return parts;
}

function cells(line: string): string[] {
  return line
    .split("|")
    .slice(1, -1)
    .map((cell) => cell.trim());
}

function table(lines: string[], index: number): [ReactNode, number] {
  const head = cells(lines[index]);
  let next = index + 2;
  const rows: string[][] = [];
  while (lines[next]?.startsWith("|")) {
    rows.push(cells(lines[next]));
    next += 1;
  }
  return [
    <table className="copilot-table" key={`table-${String(index)}`}>
      <thead>
        <tr>
          {head.map((cell, at) => (
            <th key={at}>{inline(cell)}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row, at) => (
          <tr key={at}>
            {row.map((cell, cellAt) => (
              <td key={cellAt}>{inline(cell)}</td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>,
    next,
  ];
}

function bulletList(lines: string[], index: number): [ReactNode, number] {
  const items: string[] = [];
  let next = index;
  while (lines[next]?.startsWith("- ") || lines[next]?.startsWith("* ")) {
    items.push(lines[next].slice(2));
    next += 1;
  }
  return [
    <ul key={`list-${String(index)}`}>
      {items.map((item, at) => (
        <li key={at}>{inline(item)}</li>
      ))}
    </ul>,
    next,
  ];
}

function numbered(line: string | undefined): string | undefined {
  if (line === undefined) return undefined;
  const dot = line.indexOf(". ");
  if (dot < 1) return undefined;
  if (!/^\d+$/.test(line.slice(0, dot))) return undefined;
  return line.slice(dot + 2);
}

function numberedList(lines: string[], index: number): [ReactNode, number] {
  const items: string[] = [];
  let next = index;
  let item = numbered(lines[next]);
  while (item !== undefined) {
    items.push(item);
    next += 1;
    item = numbered(lines[next]);
  }
  return [
    <ol key={`ol-${String(index)}`}>
      {items.map((entry, at) => (
        <li key={at}>{inline(entry)}</li>
      ))}
    </ol>,
    next,
  ];
}

function heading(line: string): [ReactNode, number] | undefined {
  const marks = /^(#{1,4}) /.exec(line)?.[1].length;
  if (marks === undefined) return undefined;
  const Tag = HEADINGS[marks - 1];
  return [
    <Tag key={`heading-${line}`}>{inline(line.slice(marks + 1))}</Tag>,
    1,
  ];
}

function paragraph(lines: string[], index: number): [ReactNode, number] {
  const words: string[] = [];
  let next = index;
  while (
    next < lines.length &&
    lines[next].trim() !== "" &&
    !lines[next].startsWith("|") &&
    !lines[next].startsWith("- ") &&
    !lines[next].startsWith("* ") &&
    numbered(lines[next]) === undefined &&
    heading(lines[next]) === undefined
  ) {
    words.push(lines[next]);
    next += 1;
  }
  return [<p key={`p-${String(index)}`}>{inline(words.join(" "))}</p>, next];
}

export function Markdown({ text }: Readonly<{ text: string }>) {
  const lines = text.split("\n");
  const blocks: ReactNode[] = [];
  let index = 0;
  while (index < lines.length) {
    const line = lines[index];
    if (line.trim() === "") {
      index += 1;
      continue;
    }
    const headline = heading(line);
    let block: [ReactNode, number];
    if (line.startsWith("|") && lines[index + 1]?.startsWith("|")) {
      block = table(lines, index);
    } else if (line.startsWith("- ") || line.startsWith("* ")) {
      block = bulletList(lines, index);
    } else if (numbered(line) !== undefined) {
      block = numberedList(lines, index);
    } else if (headline) {
      block = headline;
    } else {
      block = paragraph(lines, index);
    }
    blocks.push(block[0]);
    index = block[1];
  }
  return <div className="copilot-markdown">{blocks}</div>;
}
