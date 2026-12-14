using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;

namespace KeelMatrix.CliCompletions;

internal static class LocalFiles
{
    internal static void ValidatePaths(string input, string output)
    {
        if (!OperatingSystem.IsLinux() || !IsLocalPath(input) || !IsLocalPath(output) || input == output)
        {
            throw new Diagnostic(Code.Io);
        }
    }

    private static bool IsLocalPath(string path) =>
        !path.Contains("://", StringComparison.Ordinal) && !path.Contains('\0');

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

        // Keep Linux component resolution intact and use the same directory for every output operation.
        var separator = path.LastIndexOf('/');
        var parent = separator < 0 ? "." : path[..(separator + 1)];
        var name = path[(separator + 1)..];
        using var directory = LinuxFile.OpenDirectory(parent);
        LinuxFile.CheckDestination(directory, name, force, input);

        var temporary = $".km-completions-{Guid.NewGuid():N}.tmp";
        using var handle = LinuxFile.CreateTemporary(directory, temporary);
        var committed = false;
        try
        {
            using (var file = new FileStream(handle, FileAccess.Write))
            {
                for (var offset = 0; offset < script.Length;)
                {
                    cancellationToken.ThrowIfCancellationRequested();
                    var count = Math.Min(64 * 1024, script.Length - offset);
                    file.Write(script.Span.Slice(offset, count));
                    offset += count;
                }
            }
            beforeCommit?.Invoke();
            LinuxFile.CheckDestination(directory, name, force, input);
            cancellationToken.ThrowIfCancellationRequested();
            LinuxFile.Rename(directory, temporary, name, force);
            committed = true;
        }
        finally
        {
            if (!committed)
            {
                LinuxFile.RemoveTemporary(directory, temporary);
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
    private const int WriteOnly = 1;
    private const int Create = 0x40;
    private const int Exclusive = 0x80;
    private const int Directory = 0x10000;
    private const int PathOnly = 0x200000;
    private const uint OwnerReadWrite = 0x180;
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

    internal static SafeFileHandle OpenDirectory(string path)
    {
        var descriptor = Open(path, Directory | PathOnly | CloseOnExec);
        return AsHandle(descriptor);
    }

    internal static SafeFileHandle CreateTemporary(SafeFileHandle directory, string name) =>
        AsHandle(OpenAt(directory, name, WriteOnly | Create | Exclusive | CloseOnExec, OwnerReadWrite));

    private static SafeFileHandle AsHandle(int descriptor) =>
        descriptor < 0 ? throw new Diagnostic(Code.Io) : new SafeFileHandle((IntPtr)descriptor, ownsHandle: true);

    internal static void CheckDestination(SafeFileHandle directory, string path, bool force, FileIdentity? input)
    {
        if (path is "" or "." or "..")
        {
            throw new Diagnostic(Code.Io);
        }
        if (StatxAt(directory, path, NoFollow, RequestedFields, out var status) == 0)
        {
            if (!status.IsRegular)
            {
                throw new Diagnostic(Code.Io);
            }
            if (status.Identity == input)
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

    internal static void Rename(SafeFileHandle directory, string temporary, string path, bool force)
    {
        if (RenameAt2(directory, temporary, directory, path, force ? 0 : NoReplace) != 0)
        {
            throw new Diagnostic(!force && Marshal.GetLastPInvokeError() == AlreadyExists ? Code.Exists : Code.Io);
        }
    }

    // Preserve the original failure if the directory no longer permits cleanup.
    internal static void RemoveTemporary(SafeFileHandle directory, string name) => _ = UnlinkAt(directory, name, 0);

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

    [LibraryImport("libc", EntryPoint = "openat", StringMarshalling = StringMarshalling.Utf8, SetLastError = true)]
    private static partial int OpenAt(SafeFileHandle directory, string path, int flags, uint mode);

    [LibraryImport("libc", EntryPoint = "statx", StringMarshalling = StringMarshalling.Utf8, SetLastError = true)]
    private static partial int StatxAt(SafeFileHandle directory, string path, int flags, uint mask, out Stat status);

    [LibraryImport("libc", EntryPoint = "unlinkat", StringMarshalling = StringMarshalling.Utf8)]
    private static partial int UnlinkAt(SafeFileHandle directory, string path, int flags);

    [LibraryImport("libc", EntryPoint = "renameat2", StringMarshalling = StringMarshalling.Utf8, SetLastError = true)]
    private static partial int RenameAt2(
        SafeFileHandle fromDirectory, string from,
        SafeFileHandle toDirectory, string to, uint flags);
}
