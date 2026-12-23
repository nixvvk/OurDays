using System.Diagnostics;using System.Net.Http.Headers;using System.Security.Cryptography;using System.Security.Cryptography.X509Certificates;using System.Text;using System.Text.Json;
var info=JsonDocument.Parse(File.ReadAllText(args[1])).RootElement;
int port=info.GetProperty("album").GetProperty("port").GetInt32(),other=info.GetProperty("other").GetProperty("port").GetInt32();
var pin=info.GetProperty("album").GetProperty("pin").GetString();
HttpClient Client(bool pinned){var h=new HttpClientHandler{AllowAutoRedirect=false,UseCookies=false,UseProxy=false};
 if(pinned)h.ServerCertificateCustomValidationCallback=(_,c,_,_)=>c is not null&&c.GetCertHashString(HashAlgorithmName.SHA256).Equals(pin,StringComparison.OrdinalIgnoreCase);
 var x=new HttpClient(h){Timeout=TimeSpan.FromSeconds(60)};x.DefaultRequestHeaders.Authorization=new AuthenticationHeaderValue("Bearer","trial");return x;}
using var plain=Client(false);using var good=Client(true);
async Task Go(string what,HttpClient c,int p,string path="/x",int bytes=0){var t=Stopwatch.StartNew();try{
 var url=$"https://{args[0]}:{p}{path}";using var r=bytes>0?await c.PostAsync(url,new ByteArrayContent(new byte[bytes])):await c.GetAsync(url);
 Console.WriteLine($"{what} -> {(int)r.StatusCode} {await r.Content.ReadAsStringAsync()} {t.Elapsed.TotalSeconds:F2}s");
 }catch(HttpRequestException e){Console.WriteLine($"{what} -> refused {e.HttpRequestError} {e.InnerException?.GetType().Name}");}}
await Go("no pin",plain,port);await Go("wrong certificate",good,other);await Go("right pin",good,port);await Go("wrong certificate again",good,other);await Go("redirect",good,port,"/away");await Go("500 MB",good,port,"/x",500_000_000);
var w=Stopwatch.StartNew();var k=Rfc2898DeriveBytes.Pbkdf2(Encoding.ASCII.GetBytes("123456789012"),Enumerable.Repeat((byte)7,32).ToArray(),600_000,HashAlgorithmName.SHA256,32);
Console.WriteLine($"pbkdf2 600000 {Convert.ToHexString(k)[..8].ToLower()} {w.Elapsed.TotalSeconds:F2}s {Environment.OSVersion}");
