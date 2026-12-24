using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace OurDays.Import;

/// What this computer keeps for one album. Stored protected for the current Windows user (DPAPI),
/// never in the history file, a log or an error text.
public sealed record AlbumConnection(Hidden Key, string Fingerprint, string Id, string Member);

/// A code was sent and no final answer came back yet. Retrying the same code reuses the same key.
public sealed record AlbumTrial(Hidden Key, Hidden Proof);

public sealed record AlbumKey(
    AlbumConnection? Connection = null,
    AlbumTrial? Trial = null,
    bool? Ended = null,
    string[]? Addresses = null)
{
    public IReadOnlyList<string> Places => Addresses ?? [];
    public bool Decides => Connection != null || Ended == true;
}

public interface IAlbumKeys
{
    AlbumKey? Read(string albumId);
    /// Null forgets everything about this album.
    void Write(string albumId, AlbumKey? value);
    /// Known addresses per albumId. Throws KeyStore if any stored file cannot be read.
    IReadOnlyDictionary<string, string[]> Addresses();
    /// Removes stored files whose outer record cannot be read. Called only after a proven code or explicit opt-out.
    void RemoveUnreadable() { }
}

public static class AlbumKeysExtensions
{
    /// Canonical scheme://host:port for comparing album addresses.
    public static string Place(Uri address)
    {
        string scheme = address.Scheme.ToLowerInvariant();
        int port = address.IsDefaultPort ? (scheme == "https" ? 443 : 80) : address.Port;
        return $"{scheme}://{address.Host.ToLowerInvariant()}:{port}";
    }

    public static string[] ConnectedAt(this IAlbumKeys keys, Uri address)
    {
        string place = Place(address);
        return keys.Addresses()
            .Where(kv => kv.Value.Contains(place, StringComparer.Ordinal))
            .Select(kv => kv.Key)
            .ToArray();
    }

    /// The person or a proven code confirmed that another album is at this address now.
    public static void Forget(this IAlbumKeys keys, Uri address, string? exceptAlbumId)
    {
        keys.RemoveUnreadable();
        string place = Place(address);
        foreach (string old in keys.ConnectedAt(address))
        {
            if (string.Equals(old, exceptAlbumId, StringComparison.Ordinal)) continue;
            var value = keys.Held(old);
            string[] rest = value.Places.Where(p => !string.Equals(p, place, StringComparison.Ordinal)).ToArray();
            keys.Write(old, value with { Addresses = rest });
        }
    }

    /// An entry whose protected blob cannot be opened (another user or damaged secret) counts as a key
    /// that can no longer be used; replacing it atomically preserves its open addresses.
    public static AlbumKey Held(this IAlbumKeys keys, string albumId)
    {
        try
        {
            return keys.Read(albumId) ?? new AlbumKey();
        }
        catch (ConnectProblem ex) when (ex.Kind == ConnectProblemKind.KeyStore)
        {
            keys.Addresses().TryGetValue(albumId, out var places);
            var replacement = new AlbumKey(Ended: true, Addresses: places ?? []);
            keys.Write(albumId, replacement);
            return replacement;
        }
    }
}

/// Direct Windows DPAPI (CurrentUser, CRYPTPROTECT_UI_FORBIDDEN) through crypt32.dll with zero NuGet packages.
internal static class WindowsDpapi
{
    private const uint CryptProtectUiForbidden = 0x01;
    private static readonly byte[] Entropy = "ourdays-album-keys-v1"u8.ToArray();

    [StructLayout(LayoutKind.Sequential)]
    private struct DataBlob
    {
        public int cbData;
        public nint pbData;
    }

    [DllImport("crypt32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CryptProtectData(
        ref DataBlob pDataIn,
        string? szDataDescr,
        ref DataBlob pOptionalEntropy,
        nint pvReserved,
        nint pPromptStruct,
        uint dwFlags,
        out DataBlob pDataOut);

    [DllImport("crypt32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CryptUnprotectData(
        ref DataBlob pDataIn,
        nint ppszDataDescr,
        ref DataBlob pOptionalEntropy,
        nint pvReserved,
        nint pPromptStruct,
        uint dwFlags,
        out DataBlob pDataOut);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern nint LocalFree(nint hMem);

    public static byte[] Protect(byte[] plain)
    {
        if (!OperatingSystem.IsWindows())
            throw new ConnectProblem(ConnectProblemKind.KeyStore);

        var inHandle = GCHandle.Alloc(plain, GCHandleType.Pinned);
        var entHandle = GCHandle.Alloc(Entropy, GCHandleType.Pinned);
        DataBlob output = default;
        try
        {
            var input = new DataBlob { cbData = plain.Length, pbData = inHandle.AddrOfPinnedObject() };
            var entropy = new DataBlob { cbData = Entropy.Length, pbData = entHandle.AddrOfPinnedObject() };
            if (!CryptProtectData(ref input, null, ref entropy, nint.Zero, nint.Zero, CryptProtectUiForbidden, out output))
                throw new ConnectProblem(ConnectProblemKind.KeyStore);
            byte[] cipher = new byte[output.cbData];
            Marshal.Copy(output.pbData, cipher, 0, output.cbData);
            return cipher;
        }
        finally
        {
            if (output.pbData != nint.Zero)
            {
                ZeroNative(output.pbData, output.cbData);
                LocalFree(output.pbData);
            }
            if (entHandle.IsAllocated) entHandle.Free();
            if (inHandle.IsAllocated) inHandle.Free();
        }
    }

    public static byte[] Unprotect(byte[] cipher)
    {
        if (!OperatingSystem.IsWindows())
            throw new ConnectProblem(ConnectProblemKind.KeyStore);

        var inHandle = GCHandle.Alloc(cipher, GCHandleType.Pinned);
        var entHandle = GCHandle.Alloc(Entropy, GCHandleType.Pinned);
        DataBlob output = default;
        try
        {
            var input = new DataBlob { cbData = cipher.Length, pbData = inHandle.AddrOfPinnedObject() };
            var entropy = new DataBlob { cbData = Entropy.Length, pbData = entHandle.AddrOfPinnedObject() };
            if (!CryptUnprotectData(ref input, nint.Zero, ref entropy, nint.Zero, nint.Zero, CryptProtectUiForbidden, out output))
                throw new ConnectProblem(ConnectProblemKind.KeyStore);
            byte[] plain = new byte[output.cbData];
            Marshal.Copy(output.pbData, plain, 0, output.cbData);
            return plain;
        }
        finally
        {
            if (output.pbData != nint.Zero)
            {
                ZeroNative(output.pbData, output.cbData);
                LocalFree(output.pbData);
            }
            if (entHandle.IsAllocated) entHandle.Free();
            if (inHandle.IsAllocated) inHandle.Free();
        }
    }

    private static void ZeroNative(nint ptr, int length)
    {
        if (ptr == nint.Zero || length <= 0) return;
        byte[] zeros = new byte[Math.Min(length, 4096)];
        int offset = 0;
        while (offset < length)
        {
            int chunk = Math.Min(zeros.Length, length - offset);
            Marshal.Copy(zeros, 0, ptr + offset, chunk);
            offset += chunk;
        }
    }
}

/// Per-user Windows DPAPI key store. Each album has one file containing its open id and addresses
/// beside its DPAPI-protected secret, written in a single atomic move.
public sealed class DpapiAlbumKeys : IAlbumKeys
{
    private sealed record StoredAlbumKey(string AlbumId, string[] Addresses, string Secret);

    private readonly string directory;
    private readonly Action<string>? protectFile;
    private readonly object gate = new();
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);

    public DpapiAlbumKeys(string? directory = null, Action<string>? protectFile = null)
    {
        this.directory = directory ?? Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "OurDays", "keys");
        this.protectFile = protectFile;
    }

    private string KeyPath(string albumId) =>
        Path.Combine(directory, $"key-{Library.Digest("key:" + albumId.Trim())[..24].ToLowerInvariant()}.json");

    private string[] KeyFiles()
    {
        if (!Directory.Exists(directory)) return [];
        try { return Directory.GetFiles(directory, "key-*.json"); }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            throw new ConnectProblem(ConnectProblemKind.KeyStore);
        }
    }

    private StoredAlbumKey ReadEnvelope(string path)
    {
        byte[] raw;
        try { raw = File.ReadAllBytes(path); }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            throw new ConnectProblem(ConnectProblemKind.KeyStore);
        }
        if (raw.Length == 0)
            throw new ConnectProblem(ConnectProblemKind.KeyStore);
        StoredAlbumKey? env;
        try { env = JsonSerializer.Deserialize<StoredAlbumKey>(raw, Json); }
        catch (JsonException) { throw new ConnectProblem(ConnectProblemKind.KeyStore); }
        if (env == null
            || string.IsNullOrWhiteSpace(env.AlbumId)
            || env.Addresses == null
            || env.Addresses.Any(string.IsNullOrWhiteSpace)
            || string.IsNullOrWhiteSpace(env.Secret)
            || !string.Equals(Path.GetFileName(path), Path.GetFileName(KeyPath(env.AlbumId)), StringComparison.OrdinalIgnoreCase))
            throw new ConnectProblem(ConnectProblemKind.KeyStore);
        return env;
    }

    public AlbumKey? Read(string albumId)
    {
        lock (gate)
        {
            string path = KeyPath(albumId);
            if (!File.Exists(path)) return null;
            var env = ReadEnvelope(path);
            if (!string.Equals(env.AlbumId, albumId, StringComparison.Ordinal))
                throw new ConnectProblem(ConnectProblemKind.KeyStore);
            byte[] cipher;
            try { cipher = Convert.FromBase64String(env.Secret); }
            catch (FormatException) { throw new ConnectProblem(ConnectProblemKind.KeyStore); }
            if (cipher.Length == 0)
                throw new ConnectProblem(ConnectProblemKind.KeyStore);
            byte[] plain = WindowsDpapi.Unprotect(cipher);
            try
            {
                return JsonSerializer.Deserialize<AlbumKey>(plain, Json)
                    ?? throw new ConnectProblem(ConnectProblemKind.KeyStore);
            }
            catch (JsonException)
            {
                throw new ConnectProblem(ConnectProblemKind.KeyStore);
            }
            finally
            {
                CryptographicOperations.ZeroMemory(plain);
            }
        }
    }

    public void Write(string albumId, AlbumKey? value)
    {
        lock (gate)
        {
            string path = KeyPath(albumId);
            if (value == null)
            {
                if (File.Exists(path))
                {
                    try { File.Delete(path); }
                    catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
                    {
                        throw new ConnectProblem(ConnectProblemKind.KeyStore);
                    }
                }
                return;
            }

            byte[] plain = JsonSerializer.SerializeToUtf8Bytes(value, Json);
            byte[] cipher;
            try
            {
                cipher = WindowsDpapi.Protect(plain);
            }
            finally
            {
                CryptographicOperations.ZeroMemory(plain);
            }
            var envelope = new StoredAlbumKey(albumId, [.. value.Places], Convert.ToBase64String(cipher));
            WriteAtomic(path, JsonSerializer.SerializeToUtf8Bytes(envelope, Json));
        }
    }

    public IReadOnlyDictionary<string, string[]> Addresses()
    {
        lock (gate)
        {
            var result = new Dictionary<string, string[]>(StringComparer.Ordinal);
            foreach (string file in KeyFiles())
            {
                var env = ReadEnvelope(file);
                result[env.AlbumId] = [.. env.Addresses];
            }
            return result;
        }
    }

    public void RemoveUnreadable()
    {
        lock (gate)
        {
            foreach (string file in KeyFiles())
            {
                try
                {
                    ReadEnvelope(file);
                }
                catch (ConnectProblem ex) when (ex.Kind == ConnectProblemKind.KeyStore)
                {
                    try { File.Delete(file); }
                    catch (Exception delEx) when (delEx is IOException or UnauthorizedAccessException)
                    {
                        throw new ConnectProblem(ConnectProblemKind.KeyStore);
                    }
                }
            }
        }
    }

    private void WriteAtomic(string target, byte[] payload)
    {
        try
        {
            Directory.CreateDirectory(directory);
            if (!OperatingSystem.IsWindows())
                File.SetUnixFileMode(directory, UnixFileMode.UserRead | UnixFileMode.UserWrite | UnixFileMode.UserExecute);
            else
                protectFile?.Invoke(directory);

            string temp = Path.Combine(directory, $".{Path.GetFileName(target)}.{Guid.NewGuid():N}.tmp");
            try
            {
                using (var stream = new FileStream(temp, FileMode.CreateNew, FileAccess.Write, FileShare.None,
                    4096, FileOptions.WriteThrough))
                {
                    stream.Write(payload);
                    stream.Flush(flushToDisk: true);
                }
                if (!OperatingSystem.IsWindows())
                    File.SetUnixFileMode(temp, UnixFileMode.UserRead | UnixFileMode.UserWrite);
                else
                    protectFile?.Invoke(temp);
                File.Move(temp, target, overwrite: true);
            }
            catch
            {
                try { if (File.Exists(temp)) File.Delete(temp); } catch { }
                throw;
            }
        }
        catch (ConnectProblem) { throw; }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            throw new ConnectProblem(ConnectProblemKind.KeyStore);
        }
    }
}

/// Thread-safe in-memory key store for unit checks.
public sealed class MemoryAlbumKeys : IAlbumKeys
{
    private readonly Dictionary<string, AlbumKey> items = new(StringComparer.Ordinal);
    private readonly object gate = new();

    public AlbumKey? Read(string albumId)
    {
        lock (gate) return items.TryGetValue(albumId, out var value) ? value : null;
    }

    public void Write(string albumId, AlbumKey? value)
    {
        lock (gate)
        {
            if (value == null) items.Remove(albumId);
            else items[albumId] = value;
        }
    }

    public IReadOnlyDictionary<string, string[]> Addresses()
    {
        lock (gate)
        {
            return items.ToDictionary(kv => kv.Key, kv => kv.Value.Places.ToArray(), StringComparer.Ordinal);
        }
    }
}
