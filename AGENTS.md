# WBO repository instructions

This is the public WBO code and reusable asset repository. Keep the user's private business workspace outside this checkout.

When a user shares the WBO link and asks to use or install it, follow README.md's **For AI Agents** procedure. Clone with the pinned submodule, install WBO, create or reuse a separate private workspace, bind WBO_WORKSPACE, inspect Skill targets, and read the generated workspace AGENTS.md. Do not claim local installation without local access. Do not silently overwrite existing client Skills. Never invoke wbo run approve or wbo review resolve through Agent tools; a human must run them in a separate trusted terminal, with client-level deny rules configured.

For development, preserve the pinned submodule and run the WBO and upstream test suites. Use a feature branch and review changes before release.
