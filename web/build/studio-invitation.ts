import { resolve } from "node:path";
import react from "@vitejs/plugin-react";
import { build, type Plugin, type ResolvedConfig } from "vite";

// The guest document must never evaluate the authenticated application's startup chunks.
export function studioInvitation(root: string): Plugin {
    let config: ResolvedConfig;
    return {
        name: "independent-studio-invitation",
        apply: "build",
        configResolved(value) {
            config = value;
        },
        async writeBundle() {
            await build({
                configFile: false,
                root,
                mode: config.mode,
                base: config.base,
                define: config.define,
                publicDir: false,
                resolve: { alias: { "@": resolve(root, "src") } },
                plugins: [
                    react(),
                    {
                        name: "check-invitation-startup",
                        generateBundle(_, files) {
                            for (const file of Object.values(files)) {
                                if (file.type === "chunk" && file.moduleIds.some((id) => /\/src\/(?:application\.tsx|main\.tsx|router\.tsx|components\/auth\/auth-session-hydrator\.tsx)$/.test(id.replaceAll("\\", "/")))) {
                                    this.error("The invitation must render without bootstrapping an authenticated workspace.");
                                }
                            }
                        },
                    },
                ],
                build: {
                    outDir: config.build.outDir,
                    emptyOutDir: false,
                    rolldownOptions: { input: { studioEntry: resolve(root, "studio-entry.html") } },
                },
            });
        },
    };
}
