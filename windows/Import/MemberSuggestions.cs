using System.Net;

namespace OurDays.Import;

public sealed partial class AlbumClient
{
    private sealed record SuggestionReceipt(bool Ok);

    public async Task SuggestMembers(Destination album, NewMemberProposal[] proposals, CancellationToken stop)
    {
        if (album.Address.Scheme != "http" || !album.Info.SuggestMembers ||
            album.Info.AlbumId == null || album.Info.Generation == null ||
            proposals.Length is < 1 or > 40 || proposals.Length + album.Info.Members.Length > 40)
            throw new ImportProblem("Check the album and the number of people.");
        var payload = new
        {
            albumId = album.Info.AlbumId,
            generation = album.Info.Generation,
            entries = proposals.Select(p => new { name = p.Name, kind = p.Kind, group = p.Group }).ToArray()
        };
        var receipt = await CheckedRequest<SuggestionReceipt>(new Uri(album.Address, "api/import/suggestions"),
            Body(payload), HttpStatusCode.OK, stop).ConfigureAwait(false);
        if (!receipt.Ok) throw new ImportProblem("The album did not accept the list.");
    }
}
