# hermes-agent-minimax-image-generation

MiniMax image generation backend plugin for [Hermes Agent](https://github.com/0451-software/hermes-agent).

Exposes MiniMax's `image-01` model at two quality tiers:

| Model ID | Description | Speed |
|---|---|---|
| `image-01-standard` | Balanced quality and speed — **default** | ~15s |
| `image-01-live` | Higher fidelity, stronger prompt adherence | ~30s |

## Requirements

- Hermes Agent with plugin support
- `MINIMAX_API_KEY` environment variable (international) or `MINIMAX_CN_API_KEY` (China)
- Python 3.10+ with the standard library (no extra dependencies — uses `urllib`)

> **Note:** The same `MINIMAX_API_KEY` used for text generation and TTS also works here — no new credentials needed.

## Installation

Copy (or symlink) the plugin directory into your Hermes plugins directory:

```bash
# Find your Hermes home (usually ~/.hermes)
cp -r plugins/image_gen/minimax ~/.hermes/plugins/image_gen/minimax/
```

Or reference it in your `config.yaml`:

```yaml
plugins:
  enabled:
    - ~/.hermes/plugins/image_gen/minimax
```

## Configuration

In your `~/.hermes/config.yaml`:

```yaml
image_gen:
  provider: minimax   # activates this backend
  model: image-01-standard  # or image-01-live
```

Or via environment variable (escape hatch):

```bash
export MINIMAX_IMAGE_MODEL=image-01-live
```

## Usage

Once installed and configured, the MiniMax backend services all `image_generate` tool calls in Hermes:

```
You: generate an image of a sunset over mountains

(image_generate tool returns a saved image path)
```

### Aspect Ratio Mapping

| Hermes | MiniMax API |
|--------|-------------|
| `landscape` | `16:9` |
| `square` | `1:1` |
| `portrait` | `9:16` |

## Plugin Architecture

This plugin follows Hermes's pluggable image generation backend interface:

- Implements `ImageGenProvider` ABC from `agent.image_gen_provider`
- Registers via `register(ctx)` entry point
- Auto-discovered as a `kind: backend` bundled plugin

See the [hermes-agent plugins documentation](https://github.com/0451-software/hermes-agent) for the full plugin API.

## License

MIT
