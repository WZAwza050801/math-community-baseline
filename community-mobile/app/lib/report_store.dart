import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:path_provider/path_provider.dart';

/// Private, account-scoped pending reports. Never stores authentication tokens.
class ReportStore {
  ReportStore({Future<Directory> Function()? directory})
      : _directory = directory ?? getApplicationSupportDirectory;

  final Future<Directory> Function() _directory;
  static final Map<String, Future<void>> _locks = {};

  Future<T> _locked<T>(File file, Future<T> Function() operation) async {
    final previous = _locks[file.path] ?? Future<void>.value();
    final done = Completer<void>();
    _locks[file.path] = done.future;
    await previous;
    try {
      return await operation();
    } finally {
      done.complete();
      if (identical(_locks[file.path], done.future)) _locks.remove(file.path);
    }
  }

  Future<File> _file(String origin, String owner, int topicId, int postNumber) async {
    final base = await _directory();
    final folder = Directory('${base.path}${Platform.pathSeparator}pending-reports');
    await folder.create(recursive: true);
    final key = sha256.convert(utf8.encode(jsonEncode([origin, owner, topicId, postNumber])));
    return File('${folder.path}${Platform.pathSeparator}$key.json');
  }

  Future<Map<String, dynamic>?> load(String origin, String owner, int topicId, int postNumber) async {
    final file = await _file(origin, owner, topicId, postNumber);
    return _locked(file, () => _read(file, topicId, postNumber));
  }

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

  Future<void> save(String origin, String owner, int topicId, int postNumber, Map<String, dynamic> body) async {
    final file = await _file(origin, owner, topicId, postNumber);
    await _locked(file, () async {
      await file.create(exclusive: true);
      await file.writeAsString(jsonEncode(body), flush: true);
    });
  }

  Future<String?> fingerprint(String origin, String owner, int topicId, int postNumber) async {
    final file = await _file(origin, owner, topicId, postNumber);
    return _locked(file, () => _fingerprint(file));
  }

  Future<String?> _fingerprint(File file) async {
    if (!await file.exists()) return null;
    return sha256.convert(await file.readAsBytes()).toString();
  }

  Future<bool> discardIfFingerprint(String origin, String owner, int topicId, int postNumber, String expected) async {
    final file = await _file(origin, owner, topicId, postNumber);
    return _locked(file, () async {
      if (await _fingerprint(file) != expected) return false;
      await file.delete();
      return true;
    });
  }

  Future<void> clearIfMatches(String origin, String owner, int topicId, int postNumber, String intentId) async {
    final file = await _file(origin, owner, topicId, postNumber);
    await _locked(file, () async {
      final saved = await _read(file, topicId, postNumber);
      if (saved?['intentId'] == intentId) await file.delete();
    });
  }
}
