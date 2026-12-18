import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api.js";
import LookupPage from "../pages/LookupPage.jsx";

const lookup = vi.fn();
vi.mock("../api.js", async (original) => ({ ...(await original()), api: { lookup: (...a) => lookup(...a) } }));
vi.mock("../components/CenterMap.jsx", () => ({ default: () => null })); // no map in jsdom
const demo = vi.hoisted(() => ({ hint: "Demo with synthetic data. Try ID S00001, name Student 00001." }));
vi.mock("../demo.js", () => ({ get DEMO_HINT() { return demo.hint; } }));

afterEach(() => {
  cleanup();
  lookup.mockReset();
  demo.hint = "Demo with synthetic data. Try ID S00001, name Student 00001.";
});

function search(id = "S00001", name = "Student 00001") {
  render(<MemoryRouter><LookupPage /></MemoryRouter>);
  fireEvent.change(screen.getByLabelText("Student ID"), { target: { value: id } });
  fireEvent.change(screen.getByLabelText("Full name"), { target: { value: name } });
  fireEvent.click(screen.getByRole("button", { name: "Find my center" }));
}

describe("LookupPage", () => {
  it("shows the exam center card with center and distance", async () => {
    lookup.mockResolvedValue({
      student_id: "S00001", name: "Student 00001", city: "Delhi", status: "assigned",
      center: { code: "DEL-C03", name: "Delhi Exam Center 3", address: "Synthetic address 3, Delhi", lat: 28.6, lng: 77.2 },
      distance_km: 4.2, reason: null,
    });
    search();
    expect(await screen.findByText("Delhi Exam Center 3")).toBeTruthy();
    expect(screen.getByText("4.2 km")).toBeTruthy();
    expect(lookup).toHaveBeenCalledWith("S00001", "Student 00001");
  });

  it("explains an unassigned student without promising anything", async () => {
    lookup.mockResolvedValue({ student_id: "S2", name: "Two", city: "Indore", status: "unassigned",
      center: null, distance_km: null, reason: "no_centers_in_city" });
    search("S2", "Two");
    expect(await screen.findByText("No center assigned")).toBeTruthy();
    expect(screen.getByText(/no exam center in the city\. Please contact the exam office\./)).toBeTruthy();
  });

  it("not published yet", async () => {
    lookup.mockRejectedValue(new ApiError("not_found", 404, "results are not published yet"));
    search();
    expect(await screen.findByText("Results aren't published yet. Check back later.")).toBeTruthy();
  });

  it("unknown student", async () => {
    lookup.mockRejectedValue(new ApiError("not_found", 404, "no student found with that ID and name"));
    search();
    expect(await screen.findByText(/couldn't find a student with that ID and name/)).toBeTruthy();
  });

  it("asks for both fields before searching", async () => {
    render(<MemoryRouter><LookupPage /></MemoryRouter>);
    fireEvent.click(screen.getByRole("button", { name: "Find my center" }));
    expect(await screen.findByText("Enter your student ID")).toBeTruthy();
    expect(screen.getByText("Enter your full name")).toBeTruthy();
    expect(lookup).not.toHaveBeenCalled();
  });

  it("shows the demo hint", () => {
    render(<MemoryRouter><LookupPage /></MemoryRouter>);
    expect(screen.getByText("Demo with synthetic data. Try ID S00001, name Student 00001.")).toBeTruthy();
  });

  it("shows no demo hint when it is turned off", () => {
    demo.hint = null;
    render(<MemoryRouter><LookupPage /></MemoryRouter>);
    expect(screen.queryByText(/Demo with synthetic data/)).toBeNull();
  });
});
