using System.IO;
using OurDays.Import;

namespace OurDays.Desktop;

/// Serializes debounced background state saves with synchronous flushes so an older
/// snapshot can never overwrite a newer tick or a running delivery record on disk.
internal sealed class OrderedStateSaver
{
    private readonly Action<SavedAlbumState> write;
    private readonly object writeLock = new();
    private long latestVersion;
    private long completedVersion;
    private int inFlightCount;

    public OrderedStateSaver(Action<SavedAlbumState> write) => this.write = write;

    /// Optional test hook invoked on the background thread right before acquiring writeLock.
    internal Action<long>? BeforeBackgroundWrite { get; set; }

    /// Optional test hook invoked inside writeLock right before calling write(snapshot).
    internal Action<long>? InsideWriteLock { get; set; }

    public bool HasInFlight => Volatile.Read(ref inFlightCount) > 0;
    public long LatestVersion => Volatile.Read(ref latestVersion);
    public long CompletedVersion => Volatile.Read(ref completedVersion);

    /// Marks any older queued background snapshots as stale so they drop themselves.
    public long Supersede() => Interlocked.Increment(ref latestVersion);

    /// Queues a numbered snapshot to be written on a background thread unless a newer save
    /// or tick has already started.
    public Task<bool> EnqueueBackground(SavedAlbumState snapshot)
    {
        long seq = Interlocked.Increment(ref latestVersion);
        Interlocked.Increment(ref inFlightCount);
        return Task.Run(() =>
        {
            try
            {
                BeforeBackgroundWrite?.Invoke(seq);
                lock (writeLock)
                {
                    if (seq < Volatile.Read(ref latestVersion)) return false;
                    InsideWriteLock?.Invoke(seq);
                    try
                    {
                        write(snapshot);
                    }
                    catch (Exception ex) when (ex is ImportProblem or IOException or UnauthorizedAccessException)
                    {
                        return false;
                    }
                    if (seq > Volatile.Read(ref completedVersion))
                        Volatile.Write(ref completedVersion, seq);
                    return true;
                }
            }
            finally
            {
                Interlocked.Decrement(ref inFlightCount);
            }
        });
    }

    /// Waits for any currently executing write to finish, drops any older queued background
    /// saves, and synchronously writes a fresh snapshot if dirty or if an older queued save
    /// had not yet reached disk.
    public bool FlushSync(bool dirty, Func<SavedAlbumState?> buildSnapshot)
    {
        if (!dirty && !HasInFlight) return false;
        long seq = Interlocked.Increment(ref latestVersion);
        long prevVersion = seq - 1;
        lock (writeLock)
        {
            bool needsWrite = dirty || Volatile.Read(ref completedVersion) < prevVersion;
            if (!needsWrite)
            {
                Volatile.Write(ref completedVersion, seq);
                return false;
            }
            var snapshot = buildSnapshot();
            if (snapshot == null)
            {
                Volatile.Write(ref completedVersion, seq);
                return false;
            }
            InsideWriteLock?.Invoke(seq);
            try
            {
                write(snapshot);
            }
            catch (Exception ex) when (ex is ImportProblem or IOException or UnauthorizedAccessException)
            {
                return false;
            }
            Volatile.Write(ref completedVersion, seq);
            return true;
        }
    }

    /// Supersedes any queued background save and waits for any currently executing write
    /// before another direct synchronous StateStore.Save runs.
    public void SupersedeAndWait()
    {
        if (!HasInFlight) return;
        long seq = Interlocked.Increment(ref latestVersion);
        lock (writeLock)
        {
            Volatile.Write(ref completedVersion, seq);
        }
    }
}
