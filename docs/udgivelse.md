# Udgivelse

Sådan udgives en ny version på PyPI og i det officielle MCP-register. Begge kræver ejerens konti og sker derfor i hånden.

1. Hæv `version` i `pyproject.toml` og begge steder i `server.json`.
2. Byg og tjek pakken:

   ```powershell
   uv build
   uvx --isolated --from dist/danmark_mcp-<version>-py3-none-any.whl danmark-mcp
   ```

3. Udgiv på PyPI med en API-nøgle fra pypi.org (Account settings → API tokens). Nøglen skrives kun i terminalen og gemmes ikke i repoet:

   ```powershell
   uv publish
   ```

4. Udgiv i MCP-registret. PyPI-pakkens README skal indeholde linjen `<!-- mcp-name: io.github.KristianMeier/danmark-mcp -->`, som registret bruger til at bekræfte ejerskabet. Login sker med GitHub-kontoen KristianMeier:

   ```powershell
   mcp-publisher login github
   mcp-publisher publish
   ```

   `mcp-publisher` hentes fra github.com/modelcontextprotocol/registry/releases.

Kilder: modelcontextprotocol.io/registry/quickstart og modelcontextprotocol.io/registry/package-types (læst 9. dec. 2026).
