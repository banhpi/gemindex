package com.ian.gemindex;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;

import java.io.File;
import java.io.FileNotFoundException;

/** Read-only content provider that shares the downloaded update.apk with the installer. */
public class ApkProvider extends ContentProvider {
    public static final String AUTHORITY = "com.ian.gemindex.apkprovider";
    public static final String UPDATE_DIR = "updates";
    public static final String UPDATE_FILE = "update.apk";

    @Override
    public boolean onCreate() {
        return true;
    }

    private File getUpdateFile() {
        return new File(new File(getContext().getFilesDir(), UPDATE_DIR), UPDATE_FILE);
    }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        if (uri == null || !UPDATE_FILE.equals(uri.getLastPathSegment())) {
            throw new FileNotFoundException("Unknown update file");
        }
        if (mode == null || !mode.equals("r")) {
            throw new FileNotFoundException("Update file is read only");
        }
        File file = getUpdateFile();
        if (!file.exists()) {
            throw new FileNotFoundException("Update has not been downloaded");
        }
        return ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY);
    }

    @Override
    public String getType(Uri uri) {
        return "application/vnd.android.package-archive";
    }

    @Override
    public Cursor query(Uri uri, String[] projection, String selection, String[] selectionArgs, String sortOrder) {
        File file = getUpdateFile();
        String[] columns = projection != null
            ? projection
            : new String[] { OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE };
        MatrixCursor cursor = new MatrixCursor(columns, 1);
        Object[] row = new Object[columns.length];
        for (int i = 0; i < columns.length; i++) {
            if (OpenableColumns.DISPLAY_NAME.equals(columns[i])) {
                row[i] = UPDATE_FILE;
            } else if (OpenableColumns.SIZE.equals(columns[i])) {
                row[i] = file.exists() ? file.length() : 0L;
            } else {
                row[i] = null;
            }
        }
        cursor.addRow(row);
        return cursor;
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        return null;
    }

    @Override
    public int delete(Uri uri, String selection, String[] selectionArgs) {
        return 0;
    }

    @Override
    public int update(Uri uri, ContentValues values, String selection, String[] selectionArgs) {
        return 0;
    }
}
