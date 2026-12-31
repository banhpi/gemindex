const path = require("path");
const { spawnSync } = require("child_process");

// electron-builder hook: prune byte-identical WebP copies from the unpacked
// Windows app and keep every URL working through image_aliases.json.
exports.default = async function afterPack(context) {
  if (context.electronPlatformName !== "win32") return;
  const appDir = path.join(context.appOutDir, "resources", "app");
  const script = path.join(__dirname, "prune_image_duplicates.py");
  const python = process.env.PYTHON || "python";
  const result = spawnSync(python, [script, "--root", appDir], { encoding: "utf8" });
  if (result.error) throw result.error;
  if (result.status !== 0) {
    throw new Error(`Image de-duplication failed: ${result.stderr || result.stdout}`);
  }
  console.log(result.stdout.trim());
};
