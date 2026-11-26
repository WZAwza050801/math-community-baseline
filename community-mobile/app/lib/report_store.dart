import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:path_provider/path_provider.dart';

class ReportClearResult {
  const ReportClearResult({required this.removed, required this.unidentifiable});
  final int removed;
  final int unidentifiable;
}

/// Private, account-scoped pending reports. Never stores authentication tokens.
class ReportStore {
  ReportStore({Future<Directory> Function()? directory})
      : _directory = directory ?? getApplicationSupportDirectory;

  final Future<Directory> Function() _directory;
  static final Map<String, Future<void>> _locks = {};

  Future<T> _locked<T>(String origin, String owner, Future<T> Function() operation) async {
    final key = jsonEncode([origin, owner]);
    final previous = _locks[key] ?? Future<void>.value();
    final done = Completer<void>();
    _locks[key] = done.future;
    await previous;
    try {
      return await operation();
    } finally {
      done.complete();
      if (identical(_locks[key], done.future)) _locks.remove(key);
    }
  }

  Future<File> _file(String origin, String owner, int topicId, int postNumber) async {
    final base = await _directory();
    final folder = Directory('${base.path}${Platform.pathSeparator}pending-reports');
    await folder.create(recursive: true);
    final key = sha256.convert(utf8.encode(jsonEncode([origin, owner, topicId, postNumber])));
    return File('${folder.path}${Platform.pathSeparator}$key.json');
  }

  Future<Map<String, dynamic>?> load(String origin, String owner, int topicId, int postNumber) =>
      _locked(origin, owner, () async => _read(await _file(origin, owner, topicId, postNumber), topicId, postNumber));

  Future<Map<String, dynamic>?> _read(File file, int topicId, int postNumber) async {
    if (!await file.exists()) return null;
    final decoded = jsonDecode(await file.readAsString());
    if (decoded is! Map<String, dynamic> ||
        decoded['intentId'] is! String || (decoded['intentId'] as String).isEmpty ||
        !{'abuse', 'spam', 'unverified-batch'}.contains(decoded['ruleCode']) ||
        decoded['note'] is! String || (decoded['note'] as String).trim().isEmpty ||
        decoded['topicId'] != topicId || decoded['postNumber'] != postNumber) {
      throw const FormatException('待确认举报记录无效');
    }
    return decoded;
  }

  Future<void> save(String origin, String owner, int topicId, int postNumber, Map<String, dynamic> body) =>
      _locked(origin, owner, () async {
      final file = await _file(origin, owner, topicId, postNumber);
      await file.create(exclusive: true);
      await file.writeAsString(jsonEncode(body), flush: true);
    });

  Future<String?> fingerprint(String origin, String owner, int topicId, int postNumber) =>
      _locked(origin, owner, () async => _fingerprint(await _file(origin, owner, topicId, postNumber)));

  Future<String?> _fingerprint(File file) async {
    if (!await file.exists()) return null;
    return sha256.convert(await file.readAsBytes()).toString();
  }

  Future<bool> discardIfFingerprint(String origin, String owner, int topicId, int postNumber, String expected) =>
      _locked(origin, owner, () async {
      final file = await _file(origin, owner, topicId, postNumber);
      if (await _fingerprint(file) != expected) return false;
      await file.delete();
      return true;
    });

  Future<void> clearIfMatches(String origin, String owner, int topicId, int postNumber, String intentId) =>
      _locked(origin, owner, () async {
      final file = await _file(origin, owner, topicId, postNumber);
      final saved = await _read(file, topicId, postNumber);
      if (saved?['intentId'] == intentId) await file.delete();
    });

  /// A damaged legacy file cannot be attributed and must not be guessed at.
  Future<ReportClearResult> clearAccount(String origin, String owner) => _locked(origin, owner, () async {
    final base = await _directory();
    final folder = Directory('${base.path}${Platform.pathSeparator}pending-reports');
    if (!await folder.exists()) return const ReportClearResult(removed: 0, unidentifiable: 0);
    var removed = 0;
    var unidentifiable = 0;
    final filename = RegExp(r'^[0-9a-f]{64}\.json$');
    await for (final entry in folder.list(followLinks: false)) {
      final name = entry.path.split(Platform.pathSeparator).last;
      if (entry is! File || !filename.hasMatch(name)) continue;
      Object? decoded;
      try {
        decoded = jsonDecode(await entry.readAsString());
      } on FormatException {
        unidentifiable++;
        continue;
      }
      if (decoded is! Map || decoded['topicId'] is! int || decoded['postNumber'] is! int) {
        unidentifiable++;
        continue;
      }
      final expected = sha256.convert(utf8.encode(jsonEncode([origin, owner, decoded['topicId'], decoded['postNumber']])));
      if (name != '$expected.json') continue;
      await entry.delete();
      removed++;
    }
    return ReportClearResult(removed: removed, unidentifiable: unidentifiable);
  });
}
