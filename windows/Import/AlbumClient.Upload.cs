using System.Net;
using System.Net.Http.Headers;

namespace OurDays.Import;

public sealed partial class AlbumClient
{
    private async Task UploadRaw(Uri endpoint, Item item, CancellationToken stop)
    {
        var photo = item.Choice.Photo;
        using var content = new StreamContent(photo.Open());
        var headers = content.Headers;
        headers.ContentType = new MediaTypeHeaderValue("application/octet-stream");
        headers.ContentLength = photo.Bytes;
        headers.Add("X-Upload-Id", item.Id);
        headers.Add("X-Source-Id", item.Id);
        headers.Add("X-Source-Rev", photo.Revision);
        headers.Add("X-File-Name", item.Id + photo.Extension);
        if (item.FileTime is string savedTime) headers.Add("X-File-Time", savedTime);
        else if (item.DateHint is string time) headers.Add("X-Taken-At", time);
        if (photo.Data.Location is string location) headers.Add("X-Location", location);
        await Request<Batch>(new(endpoint.AbsoluteUri + "/files"), content, HttpStatusCode.Accepted, stop);
    }

    private async Task Upload(Uri endpoint, Item item, CancellationToken stop)
    {
        try { await UploadRaw(endpoint, item, stop).ConfigureAwait(false); }
        catch (StatusProblem problem) { throw new ImportProblem(problem.Message); }
    }
}
