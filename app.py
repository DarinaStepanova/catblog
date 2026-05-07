import sqlite3
import random
import hashlib
import re
from flask import Flask, render_template, request, url_for, flash, redirect
from werkzeug.exceptions import abort
from datetime import datetime

app = Flask(__name__)
app.config['SECRET_KEY'] = 'your-secret-key-here-change-in-production'

def get_db_connection():
    """Create database connection with row factory."""
    conn = sqlite3.connect('database.db')
    conn.row_factory = sqlite3.Row
    # Включаем поддержку внешних ключей для каждого соединения
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def get_post(post_id):
    """Get post by ID with 404 handling."""
    conn = get_db_connection()
    post = conn.execute(
        'SELECT p.*, '
        '(SELECT COUNT(*) FROM comments WHERE post_id = p.id AND is_approved = 1) as comment_count '
        'FROM posts p WHERE p.id = ?',
        (post_id,)
    ).fetchone()
    conn.close()
    if post is None:
        abort(404)
    return post

def get_approved_comments(post_id, parent_id=None):
    """Get approved comments for a post, optionally filtered by parent."""
    conn = get_db_connection()
    if parent_id is None:
        comments = conn.execute(
            'SELECT * FROM comments WHERE post_id = ? AND is_approved = 1 AND parent_id IS NULL '
            'ORDER BY created DESC',
            (post_id,)
        ).fetchall()
    else:
        comments = conn.execute(
            'SELECT * FROM comments WHERE post_id = ? AND is_approved = 1 AND parent_id = ? '
            'ORDER BY created ASC',
            (post_id, parent_id)
        ).fetchall()
    
    # Рекурсивно загружаем ответы для каждого комментария
    comments_with_replies = []
    for comment in comments:
        comment_dict = dict(comment)
        # Загружаем ответы на этот комментарий
        replies = get_approved_comments(post_id, parent_id=comment['id'])
        comment_dict['replies'] = replies
        comments_with_replies.append(comment_dict)
    
    conn.close()
    return comments_with_replies

def get_pending_comments():
    """Get all unapproved comments for moderation."""
    conn = get_db_connection()
    comments = conn.execute(
        'SELECT c.*, p.title as post_title FROM comments c '
        'JOIN posts p ON c.post_id = p.id '
        'WHERE c.is_approved = 0 '
        'ORDER BY c.created DESC'
    ).fetchall()
    conn.close()
    return comments

def check_spam(content):
    """Simple spam detection."""
    spam_keywords = ['buy now', 'click here', 'free money', 'casino', 'discount']
    content_lower = content.lower()
    return any(keyword in content_lower for keyword in spam_keywords)

def validate_email(email):
    """Validate email format."""
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return re.match(pattern, email) is not None

@app.route('/')
def index():
    """Main page with posts list and search."""
    conn = get_db_connection()
    
    # Get search query
    search_query = request.args.get('search', '')
    
    # Pagination
    page = request.args.get('page', 1, type=int)
    per_page = 5
    offset = (page - 1) * per_page
    
    if search_query:
        posts = conn.execute(
            'SELECT p.*, '
            '(SELECT COUNT(*) FROM comments WHERE post_id = p.id AND is_approved = 1) as comment_count '
            'FROM posts p '
            'WHERE p.title LIKE ? OR p.content LIKE ? '
            'ORDER BY p.created DESC '
            'LIMIT ? OFFSET ?',
            (f'%{search_query}%', f'%{search_query}%', per_page, offset)
        ).fetchall()
        
        total_posts = conn.execute(
            'SELECT COUNT(*) FROM posts WHERE title LIKE ? OR content LIKE ?',
            (f'%{search_query}%', f'%{search_query}%')
        ).fetchone()[0]
    else:
        posts = conn.execute(
            'SELECT p.*, '
            '(SELECT COUNT(*) FROM comments WHERE post_id = p.id AND is_approved = 1) as comment_count '
            'FROM posts p '
            'ORDER BY p.created DESC '
            'LIMIT ? OFFSET ?',
            (per_page, offset)
        ).fetchall()
        
        total_posts = conn.execute('SELECT COUNT(*) FROM posts').fetchone()[0]
    
    conn.close()
    
    total_pages = (total_posts + per_page - 1) // per_page
    
    return render_template('index.html', posts=posts, page=page, 
                         total_pages=total_pages, search_query=search_query)

@app.route('/<int:post_id>')
def post(post_id):
    """Display single post with comments."""
    post = get_post(post_id)
    comments = get_approved_comments(post_id)  # Теперь эта функция возвращает уже с replies
    
    # Generate random anti-spam question
    num1 = random.randint(1, 20)
    num2 = random.randint(1, 20)
    anti_spam_question = f"Сколько будет {num1} + {num2}?"
    anti_spam_answer = str(num1 + num2)
    
    return render_template('post.html', post=post, comments=comments,
                         anti_spam_question=anti_spam_question,
                         anti_spam_answer=anti_spam_answer)

@app.route('/create', methods=('GET', 'POST'))
def create():
    """Create new post."""
    if request.method == 'POST':
        title = request.form['title'].strip()
        content = request.form['content'].strip()
        
        if not title:
            flash('Введите заголовок!', 'danger')
        elif len(title) > 200:
            flash('Заголовок слишком длинный! Максимум 200 символов.', 'danger')
        elif not content:
            flash('Введите текст публикации!', 'danger')
        else:
            conn = get_db_connection()
            conn.execute(
                'INSERT INTO posts (title, content) VALUES (?, ?)',
                (title, content)
            )
            conn.commit()
            conn.close()
            flash('Пост был опубликован!', 'success')
            return redirect(url_for('index'))
    
    return render_template('create.html')

@app.route('/<int:id>/edit', methods=('GET', 'POST'))
def edit(id):
    """Edit existing post."""
    post = get_post(id)
    
    if request.method == 'POST':
        title = request.form['title'].strip()
        content = request.form['content'].strip()
        
        if not title:
            flash('Введите заголовок!', 'danger')
        elif len(title) > 200:
            flash('Заголовок слишком длинный! Максимум 200 символов.', 'danger')
        else:
            conn = get_db_connection()
            conn.execute(
                'UPDATE posts SET title = ?, content = ? WHERE id = ?',
                (title, content, id)
            )
            conn.commit()
            conn.close()
            flash('Пост обновлён!', 'success')
            return redirect(url_for('index'))
    
    return render_template('edit.html', post=post)

@app.route('/<int:id>/delete', methods=('POST',))
def delete(id):
    """Delete post and all related data."""
    conn = get_db_connection()
    
    try:
        # Получаем пост перед удалением для сообщения
        post = conn.execute('SELECT title FROM posts WHERE id = ?', (id,)).fetchone()
        
        if post is None:
            flash('Пост не найден!', 'danger')
            return redirect(url_for('index'))
        
        post_title = post['title']
        
        # Удаляем связанные данные в правильном порядке
        # 1. Сначала удаляем лайки
        conn.execute('DELETE FROM likes WHERE post_id = ?', (id,))
        
        # 2. Находим все комментарии этого поста
        comment_ids = conn.execute('SELECT id FROM comments WHERE post_id = ?', (id,)).fetchall()
        
        # 3. Удаляем ответы на комментарии (дочерние комментарии)
        for comment in comment_ids:
            conn.execute('DELETE FROM comments WHERE parent_id = ?', (comment['id'],))
        
        # 4. Удаляем основные комментарии
        conn.execute('DELETE FROM comments WHERE post_id = ?', (id,))
        
        # 5. Наконец удаляем сам пост
        conn.execute('DELETE FROM posts WHERE id = ?', (id,))
        
        conn.commit()
        flash(f'"{post_title}" успешно удален!', 'success')
        
    except Exception as e:
        conn.rollback()
        flash(f'Ошибка при удалении поста: {str(e)}', 'danger')
        print(f'Error deleting post {id}: {str(e)}')  # Для отладки
    finally:
        conn.close()
    
    return redirect(url_for('index'))

@app.route('/<int:post_id>/comment', methods=('POST',))
def add_comment(post_id):
    """Add comment to post with anti-spam protection."""
    post = get_post(post_id)
    
    author_name = request.form['author_name'].strip()
    author_email = request.form['author_email'].strip()
    content = request.form['content'].strip()
    anti_spam = request.form['anti_spam']
    correct_answer = request.form['anti_spam_answer']
    
    parent_id = request.form.get('parent_id')
    if parent_id:
        try:
            parent_id = int(parent_id)
        except (ValueError, TypeError):
            parent_id = None
    
    # Validation
    errors = []
    if not author_name:
        errors.append('Введите имя!')
    if not author_email:
        errors.append('Введите email!')
    elif not validate_email(author_email):
        errors.append('Неверный формат email!')
    if not content:
        errors.append('Введите текст комментария!')
    elif len(content) > 1000:
        errors.append('Комментарий слишком длинный! Максимум 1000 символов.')
    
    # Anti-spam check
    if anti_spam != correct_answer:
        errors.append('Неверный ответ на анти-спам вопрос!')
    
    # Spam detection
    if check_spam(content):
        errors.append('Ваш комментарий выглядит как спам!')
    
    if errors:
        for error in errors:
            flash(error, 'danger')
        return redirect(url_for('post', post_id=post_id))
    
    # Save comment (unapproved by default)
    conn = get_db_connection()
    if parent_id:
        conn.execute(
            'INSERT INTO comments (post_id, author_name, author_email, content, parent_id) '
            'VALUES (?, ?, ?, ?, ?)',
            (post_id, author_name, author_email, content, parent_id)
        )
    else:
        conn.execute(
            'INSERT INTO comments (post_id, author_name, author_email, content) '
            'VALUES (?, ?, ?, ?)',
            (post_id, author_name, author_email, content)
        )
    conn.commit()
    conn.close()
    
    flash('Ваш комментарий отправлен для модерации!', 'success')
    return redirect(url_for('post', post_id=post_id))

@app.route('/like/<int:post_id>/<string:like_type>', methods=('POST',))
def like_post(post_id, like_type):
    """Handle likes and dislikes."""
    if like_type not in ['like', 'dislike']:
        abort(400)
    
    user_ip = request.remote_addr
    conn = get_db_connection()
    
    # Check if user already liked/disliked
    existing = conn.execute(
        'SELECT * FROM likes WHERE post_id = ? AND user_ip = ?',
        (post_id, user_ip)
    ).fetchone()
    
    if existing:
        flash('Вы уже оценили этот пост!', 'warning')
    else:
        conn.execute(
            'INSERT INTO likes (post_id, user_ip, like_type) VALUES (?, ?, ?)',
            (post_id, user_ip, like_type)
        )
        
        # Update count
        if like_type == 'like':
            conn.execute('UPDATE posts SET likes_count = likes_count + 1 WHERE id = ?', (post_id,))
        else:
            conn.execute('UPDATE posts SET dislikes_count = dislikes_count + 1 WHERE id = ?', (post_id,))
        
        conn.commit()
        flash('Ваша реакция отправлена!', 'success')
    
    conn.close()
    return redirect(url_for('post', post_id=post_id))

@app.route('/moderate')
def moderate():
    """Moderation page for comments."""
    comments = get_pending_comments()
    stats = get_db_stats()
    return render_template('moderate.html', comments=comments, stats=stats)

@app.route('/moderate/<int:comment_id>/approve')
def approve_comment(comment_id):
    """Approve a comment."""
    conn = get_db_connection()
    conn.execute('UPDATE comments SET is_approved = 1 WHERE id = ?', (comment_id,))
    conn.commit()
    conn.close()
    flash('Комментарий подтверждён!', 'success')
    return redirect(url_for('moderate'))

@app.route('/moderate/<int:comment_id>/reject', methods=('POST',))
def reject_comment(comment_id):
    """Reject and delete a comment."""
    conn = get_db_connection()
    # Сначала удаляем ответы на этот комментарий
    conn.execute('DELETE FROM comments WHERE parent_id = ?', (comment_id,))
    # Затем удаляем сам комментарий
    conn.execute('DELETE FROM comments WHERE id = ?', (comment_id,))
    conn.commit()
    conn.close()
    flash('Комментарий отклонён и удалён!', 'success')
    return redirect(url_for('moderate'))

def get_db_stats():
    """Get database statistics."""
    conn = get_db_connection()
    try:
        stats = {
            'total_posts': conn.execute('SELECT COUNT(*) FROM posts').fetchone()[0],
            'total_comments': conn.execute('SELECT COUNT(*) FROM comments').fetchone()[0],
            'approved_comments': conn.execute('SELECT COUNT(*) FROM comments WHERE is_approved = 1').fetchone()[0],
            'pending_comments': conn.execute('SELECT COUNT(*) FROM comments WHERE is_approved = 0').fetchone()[0],
            'total_likes': conn.execute('SELECT COUNT(*) FROM likes WHERE like_type = "like"').fetchone()[0],
            'total_dislikes': conn.execute('SELECT COUNT(*) FROM likes WHERE like_type = "dislike"').fetchone()[0]
        }
    except Exception as e:
        print(f"Error getting stats: {e}")
        stats = {
            'total_posts': 0,
            'total_comments': 0,
            'approved_comments': 0,
            'pending_comments': 0,
            'total_likes': 0,
            'total_dislikes': 0
        }
    conn.close()
    return stats

@app.route('/stats')
def stats_page():
    """Display site statistics."""
    stats = get_db_stats()
    return render_template('stats.html', stats=stats)

@app.errorhandler(404)
def not_found(error):
    """Custom 404 page."""
    return render_template('404.html'), 404

@app.errorhandler(500)
def server_error(error):
    """Custom 500 page."""
    return render_template('500.html'), 500

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)