using System.Text.Json;

namespace AetherArchivist.Core;

public static class RpcProtocol
{
    public static readonly JsonSerializerOptions JsonOptions = new()
    {
        PropertyNameCaseInsensitive = true,
        WriteIndented = false,
    };

    public static string SerializeCommand(string id, string cmd, object? parameters = null)
    {
        var envelope = new RpcCommand
        {
            Id = id,
            Cmd = cmd,
            Params = parameters ?? new { },
        };
        return JsonSerializer.Serialize(envelope, JsonOptions);
    }

    public static RpcEnvelope? ParseEnvelope(string? line)
    {
        if (string.IsNullOrWhiteSpace(line))
            return null;
        try
        {
            return JsonSerializer.Deserialize<RpcEnvelope>(line, JsonOptions);
        }
        catch (JsonException)
        {
            return null;
        }
    }

    public static T? DeserializeData<T>(JsonElement element)
    {
        if (element.ValueKind is JsonValueKind.Undefined or JsonValueKind.Null)
            return default;
        return element.Deserialize<T>(JsonOptions);
    }
}
