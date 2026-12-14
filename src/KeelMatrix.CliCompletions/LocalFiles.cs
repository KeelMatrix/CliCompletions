using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;

namespace KeelMatrix.CliCompletions;

internal static class LocalFiles
{
    internal static (string Input, string Output) Resolve(string input, string output)
    {
        if (!OperatingSystem.IsLinux() || input.Contains("://", StringComparison.Ordinal)
            || output.Contains("://", StringComparison.Ordinal))
        {
            throw new Diagnostic(Code.Io);
        }

        var paths = (Input: Path.GetFullPath(input), Output: Path.GetFullPath(output));
        if (StringComparer.Ordinal.Equals(paths.Input, paths.Output))
        {
            throw new Diagnostic(Code.Io);
        }
        return paths;
    }

    internal static (ReadOnlyMemory<byte> Bytes, FileIdentity Identity) Read(string path, CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();
        using var handle = LinuxFile.OpenRegular(path, out var identity);
        using var file = new FileStream(handle, FileAccess.Read);
        if (file.Length > Limits.Input)
        {
            throw new Diagnostic(Code.Limit);
        }

        using var input = new MemoryStream(64 * 1024);
        var buffer = new byte[64 * 1024];
        while (true)
        {
            cancellationToken.ThrowIfCancellationRequested();
            var count = file.Read(buffer, 0, Math.Min(buffer.Length, Limits.Input - (int)input.Length + 1));
            if (count == 0)
            {
                return (input.GetBuffer().AsMemory(0, (int)input.Length), identity);
            }
            if (count > Limits.Input - input.Length)
            {
                throw new Diagnostic(Code.Limit);
            }
            input.Write(buffer, 0, count);
        }
    }

    internal static void Commit(
        string path, ReadOnlyMemory<byte> script, bool force, FileIdentity? input, Action? beforeCommit,
        CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();
        if (!OperatingSystem.IsLinux())
        {
            throw new Diagnostic(Code.Io);
        }

        var parent = Path.GetDirectoryName(path);
        if (parent is null || !Directory.Exists(parent))
        {
            throw new Diagnostic(Code.Io);
        }
        LinuxFile.CheckDestination(path, force, input);

        var temporary = Path.Combine(parent, $".km-completions-{Guid.NewGuid():N}.tmp");
        var owned = false;
        try
        {
            using (var file = new FileStream(temporary, new FileStreamOptions
            {
                Mode = FileMode.CreateNew,
                Access = FileAccess.Write,
                Share = FileShare.None,
                UnixCreateMode = UnixFileMode.UserRead | UnixFileMode.UserWrite,
            }))
            {
                owned = true;
                for (var offset = 0; offset < script.Length;)
                {
                    cancellationToken.ThrowIfCancellationRequested();
                    var count = Math.Min(64 * 1024, script.Length - offset);
                    file.Write(script.Span.Slice(offset, count));
                    offset += count;
                }
            }
            beforeCommit?.Invoke();
            LinuxFile.CheckDestination(path, force, input);
            cancellationToken.ThrowIfCancellationRequested();
            LinuxFile.Rename(temporary, path, force);
            owned = false;
        }
        finally
        {
            if (owned)
            {
                try
                {
                    File.Delete(temporary);
                }
                catch (Exception error) when (error is IOException or UnauthorizedAccessException)
                {
                    // Preserve the original failure if the caller removed directory access.
                }
            }
        }
    }
}

internal readonly record struct FileIdentity(uint DeviceMajor, uint DeviceMinor, ulong Inode);

internal static partial class LinuxFile
{
    private const int CurrentDirectory = -100;
    private const int NoFollow = 0x100;
    private const int EmptyPath = 0x1000;
    private const int NonBlocking = 0x800;
    private const int CloseOnExec = 0x80000;
    private const uint TypeMask = 1;
    private const uint InodeMask = 0x100;
    private const uint RequestedFields = TypeMask | InodeMask;
    private const ushort FileTypeMask = 0xf000;
    private const ushort Regular = 0x8000;
    private const int NoEntry = 2;
    private const int AlreadyExists = 17;
    private const uint NoReplace = 1;

    internal static SafeFileHandle OpenRegular(string path, out FileIdentity identity)
    {
        if (Statx(CurrentDirectory, path, 0, RequestedFields, out var status) != 0 || !status.IsRegular)
        {
            throw new Diagnostic(Code.Io);
        }

        // A raced FIFO must never block the reader. Verify the opened descriptor too.
        var descriptor = Open(path, NonBlocking | CloseOnExec);
        if (descriptor < 0)
        {
            throw new Diagnostic(Code.Io);
        }

        var handle = new SafeFileHandle((IntPtr)descriptor, ownsHandle: true);
        try
        {
            if (Statx(descriptor, "", EmptyPath, RequestedFields, out status) != 0 || !status.IsRegular)
            {
                throw new Diagnostic(Code.Io);
            }
            identity = status.Identity;
            return handle;
        }
        catch
        {
            handle.Dispose();
            throw;
        }
    }

    internal static void CheckDestination(string path, bool force, FileIdentity? input)
    {
        if (Statx(CurrentDirectory, path, NoFollow, RequestedFields, out var status) == 0)
        {
            if (!status.IsRegular || status.Identity == input)
            {
                throw new Diagnostic(Code.Io);
            }
            if (!force)
            {
                throw new Diagnostic(Code.Exists);
            }
        }
        else if (Marshal.GetLastPInvokeError() != NoEntry)
        {
            throw new Diagnostic(Code.Io);
        }
    }

    internal static void Rename(string temporary, string path, bool force)
    {
        if (RenameAt2(CurrentDirectory, temporary, CurrentDirectory, path, force ? 0 : NoReplace) != 0)
        {
            throw new Diagnostic(!force && Marshal.GetLastPInvokeError() == AlreadyExists ? Code.Exists : Code.Io);
        }
    }

    // Linux statx uses a fixed 256-byte structure with architecture-independent offsets.
    [StructLayout(LayoutKind.Explicit, Size = 256)]
    private struct Stat
    {
        [FieldOffset(0)]
        private uint mask;
        [FieldOffset(28)]
        private ushort mode;

        [FieldOffset(32)]
        private ulong inode;
        [FieldOffset(136)]
        private uint deviceMajor;
        [FieldOffset(140)]
        private uint deviceMinor;

        internal readonly bool IsRegular => (mask & RequestedFields) == RequestedFields && (mode & FileTypeMask) == Regular;
        internal readonly FileIdentity Identity => new(deviceMajor, deviceMinor, inode);
    }

    [LibraryImport("libc", EntryPoint = "open", StringMarshalling = StringMarshalling.Utf8, SetLastError = true)]
    private static partial int Open(string path, int flags);

    [LibraryImport("libc", EntryPoint = "statx", StringMarshalling = StringMarshalling.Utf8, SetLastError = true)]
    private static partial int Statx(int directory, string path, int flags, uint mask, out Stat status);

    [LibraryImport("libc", EntryPoint = "renameat2", StringMarshalling = StringMarshalling.Utf8, SetLastError = true)]
    private static partial int RenameAt2(
        int fromDirectory, string from,
        int toDirectory, string to, uint flags);
}
