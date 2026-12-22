using System.Net;
using System.Net.Sockets;
using System.Text;

// A simulated album on a port of this computer, for checks that start the real app. An HttpListener would need an
// administrator on Windows.
sealed class Loopback : IDisposable
{
    private readonly TcpListener listener = new(IPAddress.Loopback, 0);
    private readonly HttpMessageInvoker album;
    public string Url { get; }

    public Loopback(HttpMessageHandler album)
    {
        this.album = new(album);
        listener.Start();
        Url = $"http://127.0.0.1:{((IPEndPoint)listener.LocalEndpoint).Port}/";
        _ = Task.Run(Serve);
    }

    // One request for each connection and one after the other: the simulated albums are not made for more.
    private async Task Serve()
    {
        while (true)
        {
            TcpClient client;
            try { client = await listener.AcceptTcpClientAsync(); }
            catch (Exception ex) when (ex is SocketException or ObjectDisposedException or InvalidOperationException) { return; }
            using (client)
            {
                try { await Answer(client.GetStream()); }
                catch (Exception ex) { Console.Error.WriteLine("Simulated album: " + ex.Message); }
            }
        }
    }

    private async Task Answer(NetworkStream stream)
    {
        var head = new List<byte>();
        byte[] one = new byte[1];
        while (head.Count < 4 || !(head[^4] == '\r' && head[^3] == '\n' && head[^2] == '\r' && head[^1] == '\n'))
        {
            if (await stream.ReadAsync(one) == 0) return;
            head.Add(one[0]);
        }
        string[] lines = Encoding.Latin1.GetString([.. head]).Split("\r\n", StringSplitOptions.RemoveEmptyEntries);
        string[] first = lines[0].Split(' ');
        var headers = lines.Skip(1).Select(l => l.Split(':', 2)).ToDictionary(p => p[0].Trim(), p => p[1].Trim(), StringComparer.OrdinalIgnoreCase);
        byte[] body = new byte[int.Parse(headers.GetValueOrDefault("Content-Length", "0"))];
        if (headers.ContainsKey("Expect")) await stream.WriteAsync("HTTP/1.1 100 Continue\r\n\r\n"u8.ToArray());
        await stream.ReadExactlyAsync(body);

        using var request = new HttpRequestMessage(new HttpMethod(first[0]), new Uri(new Uri(Url), first[1]));
        if (body.Length > 0) request.Content = new ByteArrayContent(body);
        foreach (var (name, value) in headers)
        {
            // The simulated albums look for the headers of a file beside its bytes.
            request.Headers.TryAddWithoutValidation(name, value);
            request.Content?.Headers.TryAddWithoutValidation(name, value);
        }
        using var answer = await album.SendAsync(request, default);
        byte[] bytes = await answer.Content.ReadAsByteArrayAsync();
        string start = $"HTTP/1.1 {(int)answer.StatusCode} {answer.StatusCode}\r\nContent-Type: application/json\r\nContent-Length: {bytes.Length}\r\nConnection: close\r\n\r\n";
        await stream.WriteAsync(Encoding.Latin1.GetBytes(start));
        await stream.WriteAsync(bytes);
    }

    public void Dispose() => listener.Stop();
}
