/* Shared helpers for the document pages (admin /admin/sanitize and public /anonymisieren):
   masked Markdown export, optional mapping file, dependency-free ZIP (store) and downloads.
   Everything runs in the browser from the response the page already holds - nothing extra is sent. */
(function () {
    'use strict';

    var encoder = new TextEncoder();

    function baseName(name) {
        var base = String(name || 'dokument').replace(/\.[^.]+$/, '');
        base = base.replace(/[\\/:*?"<>|\u0000-\u001f]+/g, '_').trim();
        return base || 'dokument';
    }

    // doc = { name, data: { pages: [{page, sanitized_text}], mapping? } }
    function buildMarkdown(doc) {
        var out = ['# ' + doc.name, ''];
        var pages = doc.data.pages || [];
        pages.forEach(function (p) {
            out.push('## Seite ' + p.page, '', (p.sanitized_text || '').replace(/\s+$/, '') || '*(kein Text erkannt)*', '');
        });
        return out.join('\n');
    }

    function cell(text) {
        return String(text).replace(/\\/g, '\\\\').replace(/\|/g, '\\|').replace(/\r?\n/g, ' ');
    }

    function buildMappingMarkdown(doc) {
        var mapping = doc.data.mapping || {};
        var out = [
            '# Mapping: ' + doc.name, '',
            '> **Achtung:** Diese Datei enthält die Originalwerte im Klartext. Nicht weitergeben.', '',
            '| Platzhalter | Originalwert |', '| --- | --- |'
        ];
        Object.keys(mapping).forEach(function (key) {
            out.push('| ' + cell(key) + ' | ' + cell(mapping[key]) + ' |');
        });
        out.push('');
        return out.join('\n');
    }

    // Returns [{ name, text }] with unique file names for the given documents.
    function markdownFiles(docs, includeMapping) {
        var used = {};
        function unique(base, suffix) {
            var name = base + suffix, n = 2;
            while (used[name]) { name = base + '-' + n + suffix; n++; }
            used[name] = true;
            return name;
        }
        var files = [];
        docs.forEach(function (doc) {
            if (!doc.data) return;
            var base = baseName(doc.name);
            files.push({ name: unique(base, '.maskiert.md'), text: buildMarkdown(doc) });
            if (includeMapping && doc.data.mapping) {
                files.push({ name: unique(base, '.mapping.md'), text: buildMappingMarkdown(doc) });
            }
        });
        return files;
    }

    var crcTable = null;
    function crc32(bytes) {
        if (!crcTable) {
            crcTable = new Uint32Array(256);
            for (var n = 0; n < 256; n++) {
                var c = n;
                for (var k = 0; k < 8; k++) c = (c & 1) ? (0xEDB88320 ^ (c >>> 1)) : (c >>> 1);
                crcTable[n] = c >>> 0;
            }
        }
        var crc = 0xFFFFFFFF;
        for (var i = 0; i < bytes.length; i++) crc = crcTable[(crc ^ bytes[i]) & 0xFF] ^ (crc >>> 8);
        return (crc ^ 0xFFFFFFFF) >>> 0;
    }

    // ZIP without compression. files = [{ name, text }] -> Blob
    function zip(files) {
        var parts = [], central = [], offset = 0;
        files.forEach(function (file) {
            var name = encoder.encode(file.name);
            var data = encoder.encode(file.text);
            var crc = crc32(data);
            var local = new DataView(new ArrayBuffer(30));
            local.setUint32(0, 0x04034b50, true);
            local.setUint16(4, 20, true);
            local.setUint16(6, 0x0800, true);  // UTF-8 names
            local.setUint32(14, crc, true);
            local.setUint32(18, data.length, true);
            local.setUint32(22, data.length, true);
            local.setUint16(26, name.length, true);
            parts.push(local.buffer, name, data);

            var head = new DataView(new ArrayBuffer(46));
            head.setUint32(0, 0x02014b50, true);
            head.setUint16(4, 20, true);
            head.setUint16(6, 20, true);
            head.setUint16(8, 0x0800, true);
            head.setUint32(16, crc, true);
            head.setUint32(20, data.length, true);
            head.setUint32(24, data.length, true);
            head.setUint16(28, name.length, true);
            head.setUint32(42, offset, true);
            central.push(head.buffer, name);
            offset += 30 + name.length + data.length;
        });
        var centralSize = 0;
        central.forEach(function (p) { centralSize += p.byteLength !== undefined ? p.byteLength : p.length; });
        var end = new DataView(new ArrayBuffer(22));
        end.setUint32(0, 0x06054b50, true);
        end.setUint16(8, files.length, true);
        end.setUint16(10, files.length, true);
        end.setUint32(12, centralSize, true);
        end.setUint32(16, offset, true);
        return new Blob(parts.concat(central, [end.buffer]), { type: 'application/zip' });
    }

    function download(name, blob) {
        var url = URL.createObjectURL(blob);
        var a = document.createElement('a');
        a.href = url;
        a.download = name;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        setTimeout(function () { URL.revokeObjectURL(url); }, 10000);
    }

    function base64ToBlob(b64, type) {
        var bytes = Uint8Array.from(atob(b64), function (c) { return c.charCodeAt(0); });
        return new Blob([bytes], { type: type });
    }

    // One document -> .md (+ .mapping.md); several or `asZip` -> one ZIP.
    function downloadMarkdown(docs, includeMapping, asZip) {
        var files = markdownFiles(docs, includeMapping);
        if (!files.length) return;
        if (!asZip && files.length === 1) {
            download(files[0].name, new Blob([files[0].text], { type: 'text/markdown;charset=utf-8' }));
        } else {
            download('entityguard-maskiert.zip', zip(files));
        }
    }

    window.EGDocs = {
        baseName: baseName, buildMarkdown: buildMarkdown, buildMappingMarkdown: buildMappingMarkdown,
        markdownFiles: markdownFiles, zip: zip, download: download, base64ToBlob: base64ToBlob,
        downloadMarkdown: downloadMarkdown
    };
})();
