import { compareVersions, parseVersion } from "./version";

function cmp(a: string, b: string): number {
  const va = parseVersion(a);
  const vb = parseVersion(b);
  if (!va || !vb) throw new Error("test versions must be valid");
  return Math.sign(compareVersions(va, vb));
}

describe("parseVersion", () => {
  it("parses major.minor.patch", () => {
    expect(parseVersion("1.2.3")).toEqual([1, 2, 3]);
    expect(parseVersion("0.0.0")).toEqual([0, 0, 0]);
  });

  it.each([
    "",
    "1",
    "1.2",
    "1.2.3.4",
    "v1.2.3",
    "1.2.x",
    "1.02.3",
    "1.2.3-beta",
    " 1.2.3",
    "-1.2.3",
    "99999999999999999999.0.0",
  ])("rejects %j", (text) => {
    expect(parseVersion(text)).toBeNull();
  });
});

describe("compareVersions", () => {
  it("compares numerically, not as text", () => {
    expect(cmp("1.10.0", "1.9.0")).toBe(1);
    expect(cmp("1.9.0", "1.10.0")).toBe(-1);
    expect(cmp("2.0.0", "10.0.0")).toBe(-1);
  });

  it("is decided by the most significant differing part", () => {
    expect(cmp("2.0.0", "1.99.99")).toBe(1);
    expect(cmp("1.0.1", "1.1.0")).toBe(-1);
    expect(cmp("1.2.3", "1.2.4")).toBe(-1);
  });

  it("treats equal versions as equal", () => {
    expect(cmp("1.2.3", "1.2.3")).toBe(0);
  });
});
