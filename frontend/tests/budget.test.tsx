// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { SystemView } from "../src/Documents";
import { api } from "../src/api";

vi.mock("../src/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("../src/api")>();
  return { ...original, api: { ...original.api, budget: vi.fn() } };
});
afterEach(cleanup);
it("shows a closed real-spending gate and labels simulated values separately", async () => {
  const fixture = {mode:"closed" as const,live_spend_authorized:false,actual_spend_usd:"0.00",
    simulated_limit_usd:"0.000000000",simulated_spent_usd:"0.000000000",
    simulated_held_usd:"0.000000000",simulated_available_usd:"0.000000000",calls:0,blocked:true};
  vi.mocked(api.budget).mockResolvedValueOnce(fixture).mockResolvedValueOnce({...fixture,mode:"simulation",
    blocked:false,simulated_limit_usd:"0.100000000",simulated_spent_usd:"0.001000000"});
  render(<SystemView busy={false} run={async (_label,fn) => fn()}/>);
  fireEvent.click(screen.getByRole("button",{name:"Проверить бюджет"}));
  await screen.findByText("Live API отключён");
  expect(screen.getByText("Фактические расходы: $0.00")).toBeTruthy();
  expect(screen.queryByText("Условно использовано, USD")).toBeNull();
  fireEvent.click(screen.getByRole("button",{name:"Проверить бюджет"}));
  await screen.findByText("Тестовый бюджет активен");
  expect(screen.getByText("0.001000000")).toBeTruthy();
  expect(screen.getByText("Фактические расходы: $0.00")).toBeTruthy();
});
