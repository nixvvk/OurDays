using System.Text;
using System.Text.Json;

namespace OurDays.Import;

// One video on its way. It is saved before its first byte leaves this PC, so the transfer goes on where it stopped, also
// after the app was closed.
public sealed record SavedVideo(
    string Id,
    string Revision,
    long Bytes,
    string Client,
    string Sha256,
    double? Seconds = null,
    string? Batch = null,
    string? Video = null,
    bool Sent = false,
    int? MinimumMembers = null,
    string? KeptOut = null);

public sealed record SavedVideos(
    int Version,
    string Address,
    string? AlbumId,
    long? Generation,
    string LibraryId,
    SavedVideo[] Transfers,
    SavedDelivery? Delivery = null)
{
    public const int CurrentVersion = 1;
}

public sealed partial class StateStore
{
    // A file of its own for each album and each folder: the choices for photos stay as they are.
    private string VideoPath(Uri address, string? albumId, string libraryId) =>
        Path.Combine(directory, $"videos-{Library.Digest(Path.GetFileName(PathFor(address, albumId)) + "\n" + libraryId)[..24].ToLowerInvariant()}.json");

    // Nothing is lost with a damaged file or after a restore of the album: the album knows what it has, and the rest is sent again.
    public SavedVideos LoadVideos(Destination album, string libraryId)
    {
        var fresh = new SavedVideos(SavedVideos.CurrentVersion, album.Address.AbsoluteUri, album.Info.AlbumId, album.Info.Generation, libraryId, []);
        string path = VideoPath(album.Address, album.Info.AlbumId, libraryId);
        if (!File.Exists(path)) return fresh;
        try
        {
            var saved = JsonSerializer.Deserialize<SavedVideos>(File.ReadAllBytes(path), Json);
            return saved is { Version: SavedVideos.CurrentVersion } && saved.LibraryId == libraryId
                && saved.AlbumId == album.Info.AlbumId && saved.Generation == album.Info.Generation
                    ? saved with { Address = fresh.Address } : fresh;
        }
        catch (JsonException) { return fresh; }
    }

    public void SaveVideos(SavedVideos state)
    {
        string path = VideoPath(new Uri(state.Address), state.AlbumId, state.LibraryId);
        if (state is { Transfers.Length: 0, Delivery: null }) File.Delete(path);
        else Write(path, Encoding.UTF8.GetBytes(JsonSerializer.Serialize(state, Json)));
    }
}
