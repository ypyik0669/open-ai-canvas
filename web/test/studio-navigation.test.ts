import { describe, expect, test } from "bun:test";
import { studioDestination, studioSignInURL } from "../src/lib/studio-navigation";

const origin = "https://studio.example";
describe("studio invitation return path", () => {
    test("keeps canvas links, model selection and old director bookmarks", () => {
        for (const next of ["/canvas/paint?agent=1", "/director?model=quoted%2Fid", "/framehouse/#/director/abc", "/"]) {
            expect(studioDestination(next, origin)).toBe(next);
            const join = new URL(studioSignInURL(new URL(next, origin)), origin);
            expect(join.pathname).toBe("/join");
            expect(join.searchParams.get("next")).toBe(next);
        }
    });
    test("rejects cross-origin, normalized network paths and login loops", () => {
        for (const next of [null, "https://other.example", "//other.example", "/a/..//other.example", "/%2fother.example", "/\\other.example", "/api%2fauth/session", "/join?next=/", "/login/", "/studio-entry.html", "/foo%"]) {
            expect(studioDestination(next, origin)).toBe("/canvas");
        }
    });
});
