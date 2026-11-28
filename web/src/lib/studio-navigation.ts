export function studioDestination(value: string | null, origin: string): string {
    if (!value?.startsWith("/") || value.startsWith("//") || /[\\\u0000-\u001f\u007f]/.test(value)) return "/canvas";
    try {
        const url = new URL(value, origin);
        const pathname = decodeURIComponent(url.pathname);
        if (url.origin !== origin || pathname.startsWith("//") || pathname.includes("\\") || /^\/(?:api|oauth|team|login|join|studio-entry\.html)(?:\/|$)/i.test(pathname)) return "/canvas";
        return url.pathname + url.search + url.hash;
    } catch {
        return "/canvas";
    }
}

export function studioSignInURL(location: Pick<Location, "pathname" | "search" | "hash" | "origin">): string {
    const next = studioDestination(location.pathname + location.search + location.hash, location.origin);
    return "/join?" + new URLSearchParams({ next });
}
