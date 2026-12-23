import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";
import { describe, expect, it } from "vitest";
import { getJapanTicket, readJapanSample } from "@/lib/japan-sample";
import { SAMPLE_LABEL, StopTicket, StopTicketView } from "../StopTicket";

const frontend = fileURLToPath(new URL("../../../../../", import.meta.url));
const stopsFile = JSON.parse(readFileSync(join(frontend, "public/landing/japan/stops.json"), "utf8")) as {
  stops: { poi_id: string }[];
};
const report = readJapanSample();
const poiIds = stopsFile.stops.map(s => s.poi_id);
const html = (poiId: string, open: "none" | "both" = "both") =>
  renderToStaticMarkup(<StopTicket poiId={poiId} initialOpen={open} />);

/** Literal expectations transcribed from report.json (integer minor units already formatted by hand). */
const expected: Record<string, { reward?: string; forex?: string; alt?: string; altBenefit?: string; diff?: string }> = {
  "japan-flight": { reward: "+8,200 pts · est. value ₹8,200", alt: "Axis Atlas via direct airline", altBenefit: "₹3,280 est. benefit", diff: "₹4,920 less than HDFC Infinia via bank portal" },
  "tokyo-stay": { reward: "+6,400 pts · est. value ₹6,400", alt: "Axis Atlas via direct hotel", altBenefit: "₹2,560 est. benefit", diff: "₹3,840 less than HDFC Infinia via bank portal" },
  "tokyo-dining": { reward: "+200 pts · est. value ₹200", forex: "Forex fee ₹141.60 · net benefit ₹58.40", alt: "Axis Atlas via POS abroad", altBenefit: "−₹10.20 est. benefit", diff: "₹68.60 less than HDFC Infinia via POS abroad" },
  "kawaguchiko-transit": { reward: "+300 pts · est. value ₹300", forex: "Forex fee ₹212.40 · net benefit ₹87.60", alt: "Axis Atlas via POS abroad", altBenefit: "−₹15.30 est. benefit", diff: "₹102.90 less than HDFC Infinia via POS abroad" },
  "kawaguchiko-dining": { reward: "+165 pts · est. value ₹165", forex: "Forex fee ₹118 · net benefit ₹47", alt: "Axis Atlas via POS abroad", altBenefit: "−₹8.50 est. benefit", diff: "₹55.50 less than HDFC Infinia via POS abroad" },
  "kawaguchiko-lakeshore": {},
  "tokyo-final-walk": {},
  "japan-return": {},
};

describe("StopTicket parity with report.json", () => {
  it("covers all 8 stops of stops.json", () => {
    expect(poiIds).toHaveLength(8);
    expect(Object.keys(expected).sort()).toEqual([...poiIds].sort());
  });

  it.each(poiIds)("%s renders exactly the supplied fields", poiId => {
    const stop = report.japan_sample.stops.find(s => s.itinerary_poi_id === poiId)!;
    const ticket = getJapanTicket(report, stop.stop_id);
    const out = html(poiId);
    const want = expected[poiId]!;

    expect(out).toContain(`data-testid="ticket-${poiId}"`);
    expect(out).toContain(stop.title);
    expect(out).toContain(stop.place);
    expect(out).toContain(SAMPLE_LABEL);
    // Date stub: day, month and year are read from the ISO date string.
    const [year, , day] = stop.date.split("-");
    expect(out).toContain(`>${Number(day)}</span>`);
    expect(out).toContain(`>${year}</span>`);
    expect(out).toContain(`Date ${stop.date}`);
    expect(out).toContain(">Dec</span>");

    // Sources: one row per evidence item, each carrying its own status and date.
    const evidence = stop.evidence ?? [];
    expect(out).toContain(`Sources · ${evidence.length}`);
    expect((out.match(/Needs verification/g) ?? []).length).toBe(evidence.filter(e => e.provenance.needs_verification).length);
    expect(out).toContain("no source URL");
    for (const item of evidence) {
      expect(out).toContain(`dated ${Number(item.provenance.last_verified.split("-")[2])} `);
      expect(out).toContain(`confidence ${item.provenance.confidence}`);
    }

    if (stop.payment_state === "payable") {
      const a = ticket.assignment!;
      expect(a.card_id).toBe("hdfc-infinia");
      expect(out).toContain("Pay with <strong>HDFC Infinia</strong> via ");
      expect(out).toContain(want.reward!);
      expect(out).toContain(a.points_earned.toLocaleString("en-IN"));
      if (want.forex) expect(out).toContain(want.forex);
      else expect(out).not.toContain("Forex fee");
      // Compare slip: supplied runner-up and supplied difference, nothing recomputed.
      expect(out).toContain("Compare Axis Atlas");
      expect(out).toContain(want.alt!);
      expect(out).toContain(want.altBenefit!);
      expect(out).toContain(want.diff!);
    } else {
      expect(out).toContain("No payment needed");
      expect(out).not.toContain("Pay with");
      expect(out).not.toContain("est. value");
      expect(out).not.toContain("Compare ");
      expect(out).not.toContain("ticket-compare");
    }
  });

  it("states the return flight is included in the earlier payment and charges nothing again", () => {
    const out = html("japan-return");
    expect(out).toContain("Included in the earlier illustrative payment; not an additional charge.");
    expect(out).not.toContain("+8,200");
  });

  it("closed state hides the disclosures from the keyboard (inert) and marks them closed", () => {
    const out = html("tokyo-stay", "none");
    expect(out).toContain('aria-expanded="false"');
    expect(out).not.toContain('aria-expanded="true"');
    expect(out.match(/inert=""/g)).toHaveLength(2);
  });
});

describe("StopTicket states the report may produce", () => {
  const base = getJapanTicket(report, "tokyo-stay");
  const view = (t: typeof base) =>
    renderToStaticMarkup(<StopTicketView ticket={t} currency="INR" testId="x" initialOpen="both" />);

  it("shows a visible gap for an unknown stop instead of inventing one", () => {
    const out = renderToStaticMarkup(<StopTicket poiId="nowhere" />);
    expect(out).toContain("Data gap");
    expect(out).toContain('data-testid="ticket-nowhere"');
  });

  it("reads a zero difference as a tie", () => {
    const t = structuredClone(base);
    t.assignment!.runner_up!.delta_minor = 0;
    expect(view(t)).toContain("A tie: same estimated benefit");
  });

  it("offers no comparison when there is no runner-up", () => {
    const t = structuredClone(base);
    t.assignment!.runner_up = null;
    t.comparison = "none";
    const out = view(t);
    expect(out).not.toContain("Compare ");
    expect(out).not.toContain("ticket-compare");
  });

  it("does not invent an identity for a same-card, same-channel runner-up", () => {
    const t = structuredClone(base);
    t.comparison = "option";
    expect(view(t)).not.toContain("Compare ");
  });

  it("flags missing payment guidance, cash-only and unavailable guidance as separate states", () => {
    const missing = structuredClone(base);
    missing.assignment = null;
    missing.payment = null;
    expect(view(missing)).toContain("no payment guidance");
    const cash = structuredClone(base);
    cash.stop.payment_state = "cash_only";
    expect(view(cash)).toContain("Pay in cash");
    const unavailable = structuredClone(base);
    unavailable.stop.payment_state = "guidance_unavailable";
    expect(view(unavailable)).toContain("payment guidance is unavailable");
  });

  it("says so when a stop has no evidence", () => {
    const t = structuredClone(base);
    t.stop.evidence = [];
    expect(view(t)).toContain("lists no sources");
  });
});

describe("ticket/ does no arithmetic", () => {
  const dir = fileURLToPath(new URL("..", import.meta.url));
  const files = readdirSync(dir).filter(f => /\.(ts|tsx)$/.test(f) && f !== "vitest.config.ts");
  const arithmetic = new Set<ts.SyntaxKind>([
    ts.SyntaxKind.PlusToken, ts.SyntaxKind.MinusToken, ts.SyntaxKind.AsteriskToken, ts.SyntaxKind.SlashToken,
    ts.SyntaxKind.PercentToken, ts.SyntaxKind.AsteriskAsteriskToken, ts.SyntaxKind.PlusEqualsToken,
    ts.SyntaxKind.MinusEqualsToken, ts.SyntaxKind.AsteriskEqualsToken, ts.SyntaxKind.SlashEqualsToken,
    ts.SyntaxKind.PercentEqualsToken,
  ]);
  const unary = new Set<ts.SyntaxKind>([
    ts.SyntaxKind.PlusPlusToken, ts.SyntaxKind.MinusMinusToken, ts.SyntaxKind.PlusToken, ts.SyntaxKind.MinusToken,
  ]);

  it("finds the component sources", () => {
    expect(files).toEqual(expect.arrayContaining(["StopTicket.tsx", "format.ts"]));
  });

  it.each(files)("%s has no arithmetic operator, Math call or float parse", file => {
    const source = readFileSync(join(dir, file), "utf8");
    const kind = file.endsWith("x") ? ts.ScriptKind.TSX : ts.ScriptKind.TS;
    const sf = ts.createSourceFile(file, source, ts.ScriptTarget.Latest, true, kind);
    const found: string[] = [];
    const visit = (node: ts.Node) => {
      const at = `${file}:${sf.getLineAndCharacterOfPosition(node.getStart()).line + 1}`;
      if (ts.isBinaryExpression(node) && arithmetic.has(node.operatorToken.kind)) {
        found.push(`${at} binary ${node.operatorToken.getText()}`);
      }
      if (ts.isPrefixUnaryExpression(node) || ts.isPostfixUnaryExpression(node)) {
        const negativeLiteral =
          ts.isPrefixUnaryExpression(node) && node.operator === ts.SyntaxKind.MinusToken && ts.isNumericLiteral(node.operand);
        if (!negativeLiteral && unary.has(node.operator)) found.push(`${at} unary`);
      }
      if (ts.isPropertyAccessExpression(node) && ts.isIdentifier(node.expression) && node.expression.text === "Math") {
        found.push(`${at} Math`);
      }
      if (ts.isIdentifier(node) && ["parseFloat", "toFixed"].includes(node.text)) found.push(`${at} ${node.text}`);
      ts.forEachChild(node, visit);
    };
    visit(sf);
    expect(found).toEqual([]);
  });
});
