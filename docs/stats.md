# Compare models and setups

Type `/stats` to see what the current chat used. It works best with [named agents](isolation.md#ask-other-models), because each model and agent gets its own row.

To try it without using tokens, start `ben --demo`, send `stats` and then type `/stats`.

| Key | Action |
| --- | --- |
| **Tab** or **← →** | Switch between models, agents, prompts and runs. |
| **M** | Show the chart by tokens, cost or time. |
| **↑ ↓** | Scroll. |
| **Esc** | Close. |

- **Real time** counts each moment once, even when several agents work in parallel. It includes time Ben waits for your approval.
- **Model work** adds up every model call, so parallel agents make it longer than real time.
- **Speed** is output tokens per second, including the wait for the first token.
- A **+** after a cost means some calls had no price. **?** means none had one.

Agents report after every call. If you stop one, its finished calls still count. Agents that are still working when you quit or start `/new` are not included.

## Compare setups

Each chat is one run. Give the same task to different setups and name each chat.

```text
/stats name opus-only
Rewrite the parser and add tests
/stats rate 5

/new
/stats name opus-plus-scout
Rewrite the parser and add tests. Let scout search first
/stats rate 4

/stats compare
```

Models vary from run to run, so try each setup a few times. Runs with the same name show their average. Start each run from the same commit to keep the comparison fair.

In the shell, `ben stats compare` shows named runs from this project. Add names to pick some of them, `--all` for every project or `--json` for a script.

## Prices

Ben estimates cost from a public price list at [models.dev](https://models.dev). Chat downloads it once a week in the background. The request contains nothing about you or your project. Set `BEN_PRICES=off` to stop it, or run `ben price update` to download it now.

```sh
ben price                                      # Your model and agents
ben price set openai:gpt-4.1 2.00 8.00 0.50    # USD per million input, output and cached tokens
ben price reset openai:gpt-4.1
```

A new price applies to new calls. Earlier calls keep theirs.

- Cached input, cache writes and long requests use their own rates when the list has them.
- ChatGPT, Grok and OpenCode Go sign-ins use a plan. Ben shows what the same calls cost through the API, separate from money spent.
- Servers on your computer or local network are free unless you set a price.
- `--input-price` and `--output-price` override everything for one run. They charge cached input at the full rate.

Chats saved before Ben 0.10.0 only have totals.
