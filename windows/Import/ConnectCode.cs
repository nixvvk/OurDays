using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace OurDays.Import;

// A computer connects with the code of an administrator (docs/plans/preview-6-people-contract.md, section 2).
// The album and both import apps share Fixtures/ImportConnect.json so all three produce the exact same values.

/// A key or a proof. Printing it, also inside another object, reveals nothing.
[JsonConverter(typeof(HiddenJsonConverter))]
public readonly struct Hidden : IEquatable<Hidden>
{
    internal string Text { get; }

    public Hidden(string text) => Text = text ?? "";

    public bool IsEmpty => string.IsNullOrEmpty(Text);
    public override string ToString() => "(hidden)";
    public bool Equals(Hidden other) => string.Equals(Text, other.Text, StringComparison.Ordinal);
    public override bool Equals(object? obj) => obj is Hidden other && Equals(other);
    public override int GetHashCode() => StringComparer.Ordinal.GetHashCode(Text);
    public static bool operator ==(Hidden left, Hidden right) => left.Equals(right);
    public static bool operator !=(Hidden left, Hidden right) => !left.Equals(right);
}

internal sealed class HiddenJsonConverter : JsonConverter<Hidden>
{
    public override Hidden Read(ref Utf8JsonReader reader, Type typeToConvert, JsonSerializerOptions options) =>
        new(reader.GetString() ?? "");

    public override void Write(Utf8JsonWriter writer, Hidden value, JsonSerializerOptions options) =>
        writer.WriteStringValue(value.Text);
}

public enum ConnectProblemKind
{
    Code,
    TooMany,
    NotOffered,
    Silent,
    OtherAlbum,
    Ended,
    Waiting,
    KeyStore
}

/// Why a connected computer sends nothing. None of these messages holds a code, a key or an address.
public sealed class ConnectProblem(ConnectProblemKind kind, bool ukrainian = false)
    : ImportProblem(MessageFor(kind, ukrainian))
{
    public ConnectProblemKind Kind { get; } = kind;

    public string Text(bool ukrainian = false) => MessageFor(Kind, ukrainian);

    public static string MessageFor(ConnectProblemKind kind, bool ukrainian = false) => kind switch
    {
        ConnectProblemKind.Code => ukrainian
            ? "Цей код не підходить. Перевірте 12 цифр або попросіть в адміністратора новий код."
            : "This code is not valid. Check the 12 digits, or ask an administrator for a new code.",
        ConnectProblemKind.TooMany => ukrainian
            ? "Забагато неправильних кодів. Спробуйте за 15 хвилин."
            : "Too many wrong codes. Try again in 15 minutes.",
        ConnectProblemKind.NotOffered => ukrainian
            ? "Цей альбом ще не приймає кодів. Код створює адміністратор на сторінці альбому."
            : "This album does not take a code yet. An administrator makes it on the album’s page.",
        ConnectProblemKind.Silent => ukrainian
            ? "Альбом не відповідає цьому комп’ютеру. Спробуйте пізніше або попросіть в адміністратора новий код."
            : "The album does not answer this computer. Try again later, or ask an administrator for a new code.",
        ConnectProblemKind.OtherAlbum => ukrainian
            ? "Це не той альбом, до якого під’єднано цей комп’ютер, або альбом відновили з копії. Попросіть в адміністратора новий код."
            : "This is not the album that this computer was connected to, or the album was restored. Ask an administrator for a new code.",
        ConnectProblemKind.Ended => ukrainian
            ? "Цей комп’ютер більше не під’єднано до альбому. Попросіть в адміністратора новий код."
            : "This computer is no longer connected to the album. Ask an administrator for a new code.",
        ConnectProblemKind.Waiting => ukrainian
            ? "Альбом відновили з копії. Адміністратор має знову дозволити цьому комп’ютеру надсилати."
            : "The album was restored. An administrator has to let this computer send again.",
        ConnectProblemKind.KeyStore => ukrainian
            ? "Windows не зміг відкрити захищений ключ для цього альбому. Попросіть в адміністратора новий код."
            : "Windows could not open the protected key for this album. Ask an administrator for a new code.",
        _ => ukrainian
            ? "Альбом не відповідає цьому комп’ютеру. Спробуйте пізніше або попросіть в адміністратора новий код."
            : "The album does not answer this computer. Try again later, or ask an administrator for a new code."
    };
}

public static class ConnectCode
{
    public const int Rounds = 600_000;
    public const int NameLength = 60; // Unicode code points, as the album counts them.

    /// The 12 ASCII digits, ignoring spaces and hyphens. Null when this is not a 12-digit code.
    public static string? Digits(string? typed)
    {
        if (string.IsNullOrEmpty(typed)) return null;
        var chars = new char[12];
        int count = 0;
        foreach (char c in typed)
        {
            if (char.IsWhiteSpace(c) || c == '-') continue;
            if (c is < '0' or > '9' || count == 12) return null;
            chars[count++] = c;
        }
        return count == 12 ? new string(chars) : null;
    }

    /// 32 random bytes encoded as 43 characters of base64url without padding.
    public static Hidden MakeKey()
    {
        byte[] raw = RandomNumberGenerator.GetBytes(32);
        try
        {
            return new Hidden(Convert.ToBase64String(raw)
                .Replace('+', '-')
                .Replace('/', '_')
                .TrimEnd('='));
        }
        finally
        {
            CryptographicOperations.ZeroMemory(raw);
        }
    }

    public static string KeyHash(Hidden key) => KeyHash(key.Text);

    public static string KeyHash(string key)
    {
        byte[] utf8 = Encoding.UTF8.GetBytes(key);
        try
        {
            return Hex(SHA256.HashData(utf8));
        }
        finally
        {
            CryptographicOperations.ZeroMemory(utf8);
        }
    }

    /// `fingerprint`: lowercase SHA-256 hex of the certificate this app saw (empty when no encrypted port).
    public static byte[] Secret(string code, string albumId, string fingerprint)
    {
        byte[] pwd = Encoding.UTF8.GetBytes(code);
        byte[] salt = Encoding.UTF8.GetBytes($"ourdays-connect-1\n{albumId}\n{fingerprint}");
        try
        {
            return Rfc2898DeriveBytes.Pbkdf2(pwd, salt, Rounds, HashAlgorithmName.SHA256, 32);
        }
        finally
        {
            CryptographicOperations.ZeroMemory(pwd);
            CryptographicOperations.ZeroMemory(salt);
        }
    }

    public static string AppProof(ReadOnlySpan<byte> secret, string keyHash)
    {
        byte[] msg = Encoding.UTF8.GetBytes($"app\n{keyHash}");
        return Hex(HMACSHA256.HashData(secret, msg));
    }

    public static bool IsAlbumProof(string? proof, ReadOnlySpan<byte> secret, string keyHash, string connection, string member)
    {
        if (!IsHex(proof, 64)) return false;
        byte[] actual = Convert.FromHexString(proof!);
        byte[] expected = HMACSHA256.HashData(secret, Encoding.UTF8.GetBytes($"album\n{keyHash}\n{connection}\n{member}"));
        return CryptographicOperations.FixedTimeEquals(actual, expected);
    }

    /// The computer's name as the album accepts it: no control characters, surrogates, line/paragraph separators
    /// or BiDi overrides, trimmed, at most 60 Unicode code points.
    public static string CleanName(string? computer)
    {
        if (string.IsNullOrEmpty(computer)) return "";
        var kept = new StringBuilder(computer.Length);
        Span<char> buf = stackalloc char[2];
        for (int i = 0; i < computer.Length; i++)
        {
            Rune r;
            char c = computer[i];
            if (char.IsHighSurrogate(c) && i + 1 < computer.Length && char.IsLowSurrogate(computer[i + 1]))
            {
                r = new Rune(c, computer[i + 1]);
                i++;
            }
            else if (char.IsSurrogate(c))
            {
                continue;
            }
            else
            {
                r = new Rune(c);
            }
            var cat = Rune.GetUnicodeCategory(r);
            if (cat is UnicodeCategory.Control or UnicodeCategory.Surrogate
                or UnicodeCategory.LineSeparator or UnicodeCategory.ParagraphSeparator)
                continue;
            if (r.Value is (>= 0x202A and <= 0x202E) or (>= 0x2066 and <= 0x2069))
                continue;
            kept.Append(buf[..r.EncodeToUtf16(buf)]);
        }
        string trimmed = kept.ToString().Trim();
        var limited = new StringBuilder(trimmed.Length);
        int seen = 0;
        foreach (Rune r in trimmed.EnumerateRunes())
        {
            if (seen == NameLength) break;
            limited.Append(buf[..r.EncodeToUtf16(buf)]);
            seen++;
        }
        return limited.ToString().Trim();
    }

    public static string Hex(ReadOnlySpan<byte> bytes) =>
        Convert.ToHexString(bytes).ToLowerInvariant();

    public static bool IsHex(string? text, int count) =>
        text != null && text.Length == count && text.All(c => c is (>= '0' and <= '9') or (>= 'a' and <= 'f'));
}
