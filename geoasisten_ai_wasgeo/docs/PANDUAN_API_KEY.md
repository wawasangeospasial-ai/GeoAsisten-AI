# AI Provider and API Key Configuration Guide

## 1. Open GeoAsisten settings

1. Open QGIS and the GeoAsisten panel.
2. Open **Settings**.
3. The settings dialog provides **Provider**, **Base URL**, **API Key**, and **Model** fields, as well as **Refresh Models**, **Test Connection**, and **Save** buttons.

The menu or toolbar entry used to open the panel may vary slightly depending on the QGIS interface and plugin installation.

## 2. Select a provider

The package includes the following provider presets:

| Provider | Default Base URL | API key |
|---|---|---|
| Anthropic | `https://api.anthropic.com/v1` | Required |
| OpenAI | `https://api.openai.com/v1` | Required |
| Groq | `https://api.groq.com/openai/v1` | Required |
| OpenRouter | `https://openrouter.ai/api/v1` | Required |
| Google Gemini | `https://generativelanguage.googleapis.com/v1beta` | Required |
| Google Gemini (OpenAI-Compatible) | `https://generativelanguage.googleapis.com/v1beta/openai` | Required |
| DeepSeek | `https://api.deepseek.com/v1` | Required |
| Mistral | `https://api.mistral.ai/v1` | Required |
| xAI (Grok) | `https://api.x.ai/v1` | Required |
| Ollama (Local) | `http://localhost:11434` | Not required |
| LM Studio | `http://localhost:1234/v1` | Not required |
| Custom / OpenAI-Compatible | `http://localhost:8000/v1` | Not required by the preset; depends on the server |

Base URLs and model lists may change as provider services evolve. Check the provider's documentation for currently supported endpoints and models. Models displayed by the plugin may come from presets/cache or from a request to the provider.

## 3. Configure QGIS Authentication Manager

API keys are stored using QGIS Authentication Manager rather than as plain text in the plugin settings.

Before saving a cloud API key:

1. Open QGIS authentication settings.
2. Configure the QGIS Master Password.
3. Make sure QGIS can unlock or verify the Master Password.
4. Make sure Authentication Manager is enabled.
5. Return to the GeoAsisten settings dialog.

If QGIS requests the Master Password, enter it only in the official QGIS dialog. Do not put it in chat, logs, projects, or documentation.

## 4. Enter an API key and test the connection

1. Select the provider you want to use.
2. Check the Base URL.
3. Enter the API key in the **API Key** field. The field uses password-style masking.
4. Click **Refresh Models** to request the available model list, if supported by the provider.
5. Select a model from the list.
6. Click **Test Connection**.
7. Confirm that the status indicates a successful connection/model test.
8. Click **Save** to store the configuration.

For Ollama or LM Studio, start the local server first and make sure the address and port are correct. An API key is usually not required for the local presets.

## 5. API key security

- Never share your API key or QGIS Master Password.
- Do not include credentials in screenshots or bug reports.
- Do not share a QGIS profile ZIP that may contain authentication data.
- Use HTTPS for remote provider endpoints.
- For Google Gemini, the API key is sent through the HTTP `x-goog-api-key` header, not as a URL parameter.
- The plugin validates endpoint URLs: HTTP is allowed only for local hosts such as `localhost`, `127.0.0.1`, and `::1`.
- If the Master Password is unavailable or Authentication Manager fails, saving the API key may fail. Resolve the QGIS authentication issue and try saving again.

## 6. Troubleshooting

**Connection test failed**
- Check your internet connection or local server status.
- Check the provider, Base URL, and model.
- Click **Refresh Models**, then select the correct model.
- Make sure the API key is active and has access/quota with the provider.

**The API key cannot be saved**
- Make sure QGIS Authentication Manager is enabled.
- Make sure the Master Password has been configured and can be unlocked.
- Do not copy the API key into another settings field as a workaround.

**A local model cannot be found**
- Make sure Ollama or LM Studio is running.
- Make sure the model has been downloaded/loaded on the local server.
- Check the port and Base URL.

## 7. Cost and privacy notes

Using a cloud provider may incur charges under that provider's pricing and terms. Prompts and project context sent to the provider are processed under that provider's privacy policy. Do not send geospatial or other sensitive information without authorization.
