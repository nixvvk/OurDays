/// "Try the demo" in the real window: nothing goes to the network, and a saved import stays as it is.
internal static partial class DesktopUiCheck
{
    private static void CheckDemo(string exePath, string photoFolder, string parentRoot, string stateDir, LoopbackAlbumServer server)
    {
        string own = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "OurDays");
        string before = Contents(stateDir), ownBefore = Contents(own);
        int connections = server.Connections;
        Assert(before.Contains("album-", StringComparison.Ordinal), "Expected a saved import before the demo");
        // Set by a person who wants to see the pages.
        string? pictures = Environment.GetEnvironmentVariable("OURDAYS_DEMO_PICTURES");
        foreach (string[] language in new[] { Array.Empty<string>(), ["--uk"] })
        {
            var result = RunDesktop(exePath,
                ["--verify-ui", "--url", server.Url, "--folder", photoFolder, "--state-dir", stateDir, "--mode", "demo", .. language,
                    .. pictures == null ? Array.Empty<string>() : ["--pictures", pictures]],
                Path.Combine(parentRoot, $"p4-result-demo-{language.Length}.json"));
            Assert(result.Ok, $"The demo failed: {result.Error}");
            Assert(result.Steps.Any(s => s.StartsWith("demo-export-", StringComparison.Ordinal)) && result.Steps.Any(s => s.StartsWith("demo-folder-", StringComparison.Ordinal)),
                "Expected the demo with both sources");
            Console.WriteLine($"  Demo: {string.Join(", ", result.Steps)}");
        }
        Assert(server.Connections == connections, $"The demo connected to the album {server.Connections - connections} times");
        Assert(Contents(stateDir) == before, "The demo changed a saved import");
        Assert(Contents(own) == ownBefore, "The demo wrote to the settings of the app");
    }

    private static string Contents(string folder) => !Directory.Exists(folder) ? "(none)" : string.Join("\n",
        Directory.EnumerateFiles(folder, "*", SearchOption.AllDirectories).Order(StringComparer.Ordinal)
            .Select(file => $"{file} {File.GetLastWriteTimeUtc(file):O} {Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(File.ReadAllBytes(file)))}"));
}
