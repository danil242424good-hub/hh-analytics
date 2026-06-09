import streamlit as st
import sqlite3
import pandas as pd
import plotly.express as px
from datetime import datetime

# Настройка страницы дашборда (делаем её красивой и широкой)
st.set_page_config(page_title="HR-Аналитика: Здоровье Вакансий", layout="wide")

st.title("💼 Панель HR-Аналитики & Здоровья Вакансий")
st.write("Интерактивная оценка привлекательности ваших вакансий на основе реального поведения соискателей.")

# Функция для безопасного подключения к базе данных
def get_connection():
    return sqlite3.connect('hh_analytics.db')

# Загружаем список вакансий из базы данных
conn = get_connection()
try:
    vacancies_df = pd.read_sql_query("SELECT id, title, city, expires_at FROM vacancies", conn)
except Exception:
    vacancies_df = pd.DataFrame()
conn.close()

if vacancies_df.empty:
    st.warning("В базе данных пока нет вакансий. Пожалуйста, убедитесь, что вы успешно запустили `import_history.py`.")
else:
    # Создаем удобный словарь для выпадающего списка в боковом меню
    vacancy_options = {f"{row['title']} ({row['city']})": row['id'] for _, row in vacancies_df.iterrows()}
    
    # --- БОКОВАЯ ПАНЕЛЬ С ФИЛЬТРАМИ ---
    st.sidebar.header("⚙️ Настройки и Фильтры")
    selected_vacancy_name = st.sidebar.selectbox("Выберите вакансию для анализа:", list(vacancy_options.keys()))
    selected_vacancy_id = vacancy_options[selected_vacancy_name]
    
    # Получаем информацию о выбранной вакансии для плашки в боковом меню
    selected_vac_info = vacancies_df[vacancies_df['id'] == selected_vacancy_id].iloc[0]
    st.sidebar.markdown("---")
    st.sidebar.markdown(f"📍 **Регион:** {selected_vac_info['city']}")
    st.sidebar.markdown(f"📅 **Истекает:** {selected_vac_info['expires_at']}")
    
    # Загружаем статистику из базы по выбранной вакансии
    conn = get_connection()
    stats_df = pd.read_sql_query(f"""
        SELECT date, views_total, applies_total, calls_total, in_progress_total, resumes_total 
        FROM vacancy_stats 
        WHERE vacancy_id = {selected_vacancy_id}
        ORDER BY date ASC
    """, conn)
    conn.close()
    
    if stats_df.empty:
        st.info("По выбранной вакансии пока нет записей статистики.")
    else:
        # Преобразуем текстовые даты из БД в правильный формат
        stats_df['date'] = pd.to_datetime(stats_df['date'])
        
        # Гарантируем строгую хронологическую сортировку перед расчетами
        stats_df = stats_df.sort_values('date').reset_index(drop=True)
        
        # --- РАСЧЕТ ПОСУТОЧНОЙ ДИНАМИКИ (ДЕЛТЫ) ---
        stats_df['views_daily'] = stats_df['views_total'].diff()
        stats_df['applies_daily'] = stats_df['applies_total'].diff()
        
        if not stats_df.empty:
            stats_df.loc[stats_df.index[0], 'views_daily'] = stats_df['views_total'].iloc[0]
            stats_df.loc[stats_df.index[0], 'applies_daily'] = stats_df['applies_total'].iloc[0]
            
        stats_df['views_daily'] = stats_df['views_daily'].clip(lower=0).astype(int)
        stats_df['applies_daily'] = stats_df['applies_daily'].clip(lower=0).astype(int)
        
        # Настраиваем выбор диапазона дат
        min_date = stats_df['date'].min().date()
        max_date = stats_df['date'].max().date()
        
        if min_date == max_date:
            st.sidebar.info(f"Доступна статистика за одну дату: {min_date}")
            selected_dates = (min_date, max_date)
        else:
            selected_dates = st.sidebar.date_input(
                "Выберите период времени:",
                value=(min_date, max_date),
                min_value=min_date,
                max_value=max_date,
                key=f"date_picker_{selected_vacancy_id}"
            )
            
        # Фильтруем таблицу по выбранным датам
        if len(selected_dates) == 2:
            start_date, end_date = selected_dates
            filtered_df = stats_df[(stats_df['date'].dt.date >= start_date) & (stats_df['date'].dt.date <= end_date)]
        else:
            filtered_df = stats_df
            
        if filtered_df.empty:
            st.warning("За выбранный период нет данных.")
        else:
            # Считаем прирост за выбранный период (дельту)
            first_row = filtered_df.iloc[0]
            last_row = filtered_df.iloc[-1]
            
            delta_views = int(last_row['views_total'] - first_row['views_total'])
            delta_applies = int(last_row['applies_total'] - first_row['applies_total'])
            delta_calls = int(last_row['calls_total'] - first_row['calls_total'])
            
            # Если выбран всего один день, показываем текущие абсолютные значения
            show_absolute = len(filtered_df) == 1
            
            # Расчет конверсии
            views_for_conv = delta_views if not show_absolute else int(last_row['views_total'])
            applies_for_conv = delta_applies if not show_absolute else int(last_row['applies_total'])
            conversion = (applies_for_conv / views_for_conv) * 100 if views_for_conv > 0 else 0.0

            # --- 🟢🟡🔴 ИНДИКАТОР ЗДОРОВЬЯ ВАКАНСИИ ---
            st.subheader("🏥 Оценка здоровья вакансии")
            
            if conversion >= 10.0:
                st.success(f"""
                🟢 **ОТЛИЧНОЕ ЗДОРОВЬЕ (Конверсия {conversion:.2f}%)** 
                * **Вердикт:** Ваша вакансия очень привлекательна для соискателей. Описание обязанностей, условия и уровень заработной платы составлены отлично.
                * **Рекомендация:** Ничего менять не нужно. Поток откликов стабильный. Достаточно периодически поднимать вакансию в поиске для поддержания охвата.
                """)
            elif conversion >= 5.0:
                st.warning(f"""
                🟡 **СРЕДНЕЕ ЗДОРОВЬЕ (Конверсия {conversion:.2f}%)** 
                * **Вердикт:** Вакансия работает в пределах нормы, но имеет скрытый потенциал для роста. Соискатели интересуются предложением, но откликается только каждый 10-15й.
                * **Рекомендация:** Попробуйте сделать описание чуть более лаконичным, четко выделите ключевые преимущества (например, обучение, график, бонусы) и проверьте, не завышены ли требования в тексте.
                """)
            else:
                st.error(f"""
                🔴 **ТРЕБУЕТ ВНИМАНИЯ (Конверсия {conversion:.2f}%)** 
                * **Вердикт:** Очень низкая конверсия в отклик. Соискатели активно заходят на страницу вакансии, но уходят без отклика. Текст вакансии или условия их отпугивают.
                * **Рекомендация:** Срочно перепишите описание. Уберите сложные «простыни» текста, снизьте жесткость первичных требований. Обязательно проанализируйте зарплаты конкурентов в вашем регионе — возможно, ваше предложение ниже рынка.
                """)

            st.markdown("---")

            # --- БЛОК КЛЮЧЕВЫХ МЕТРИК ---
            st.subheader("📈 Показатели за выбранный период")
            col1, col2, col3, col4 = st.columns(4)
            
            with col1:
                val = int(last_row['views_total']) if show_absolute else delta_views
                label = "👁️ Просмотров всего" if show_absolute else "👁️ Прирост просмотров"
                st.metric(label=label, value=f"+{val}" if not show_absolute else val)
                
            with col2:
                val = int(last_row['applies_total']) if show_absolute else delta_applies
                label = "📩 Откликов всего" if show_absolute else "📩 Прирост откликов"
                st.metric(label=label, value=f"+{val}" if not show_absolute else val)
                
            with col3:
                val = int(last_row['calls_total']) if show_absolute else delta_calls
                label = "📞 Звонков всего" if show_absolute else "📞 Прирост звонков"
                st.metric(label=label, value=f"+{val}" if not show_absolute else val)
                
            with col4:
                st.metric(label="🎯 Конверсия в отклик", value=f"{conversion:.2f}%")
            
            st.markdown("---")
            
            # --- БЛОК ГРАФИКОВ И ВОРОНКИ ---
            st.subheader("📊 Аналитика и Воронка Найма")
            
            # Создаем вкладки для разного типа анализа
            tab1, tab2 = st.tabs(["🔄 Посуточный анализ & Воронка", "📈 Общий рост накоплением"])
            
            with tab1:
                # Разделяем экран на две колонки: слева график динамики, справа - воронка
                col_chart, col_funnel = st.columns([3, 2])
                
                with col_chart:
                    st.write("**Динамика активности по дням:**")
                    chart_data_daily = filtered_df.copy()
                    chart_data_daily['Дата'] = chart_data_daily['date'].dt.strftime('%d.%m')
                    
                    df_melted_daily = chart_data_daily.melt(
                        id_vars=['Дата'], 
                        value_vars=['views_daily', 'applies_daily'],
                        var_name='Показатель', 
                        value_name='Количество'
                    )
                    
                    df_melted_daily['Показатель'] = df_melted_daily['Показатель'].map({
                        'views_daily': 'Просмотры',
                        'applies_daily': 'Отклики'
                    })
                    
                    fig_daily_line = px.line(
                        df_melted_daily,
                        x='Дата',
                        y='Количество',
                        color='Показатель',
                        markers=True,
                        text='Количество'
                    )
                    
                    fig_daily_line.update_traces(
                        line_shape='spline',
                        textposition='top center',
                        textfont=dict(size=11, color='black')
                    )
                    
                    fig_daily_line.update_traces(
                        selector=dict(name='Просмотры'),
                        fill='tozeroy',
                        fillcolor='rgba(31, 119, 180, 0.08)',
                        line=dict(width=3, color='#1f77b4')
                    )
                    
                    fig_daily_line.update_traces(
                        selector=dict(name='Отклики'),
                        fill='tozeroy',
                        fillcolor='rgba(44, 160, 44, 0.08)',
                        line=dict(width=3, color='#2ca02c')
                    )
                    
                    fig_daily_line.update_layout(
                        legend_title_text='',
                        plot_bgcolor='white',
                        paper_bgcolor='white',
                        margin=dict(l=10, r=10, t=20, b=10),
                        height=420,
                        xaxis=dict(showgrid=False, linecolor='#e0e0e0'),
                        yaxis=dict(showgrid=True, gridcolor='#f5f5f5', linecolor='#e0e0e0', title=None)
                    )
                    fig_daily_line.update_yaxes(rangemode="tozero")
                    fig_daily_line.update_xaxes(type='category')
                    
                    st.plotly_chart(fig_daily_line, use_container_width=True)
                
                with col_funnel:
                    st.write("**Воронка конверсии кандидатов:**")
                    
                    # Подготавливаем данные для воронки найма
                    in_progress_val = int(last_row['in_progress_total'])
                    
                    funnel_data = pd.DataFrame({
                        "Этап": ["1. Просмотры", "2. Отклики", "3. В работе (Резюме)"],
                        "Количество": [views_for_conv, applies_for_conv, in_progress_val]
                    })
                    
                    # Строим красивую воронку Plotly
                    fig_funnel = px.funnel(
                        funnel_data,
                        x='Количество',
                        y='Этап',
                        color_discrete_sequence=['#4c78a8'] # Спокойный сине-стальной цвет
                    )
                    
                    fig_funnel.update_layout(
                        margin=dict(l=10, r=10, t=20, b=10),
                        height=420
                    )
                    
                    st.plotly_chart(fig_funnel, use_container_width=True)
            
            with tab2:
                st.write("**Общий кумулятивный рост (нарастающий итог):**")
                chart_data_cumulative = filtered_df.copy()
                chart_data_cumulative['Дата'] = chart_data_cumulative['date'].dt.strftime('%d.%m')
                
                df_melted_cumulative = chart_data_cumulative.melt(
                    id_vars=['Дата'], 
                    value_vars=['views_total', 'applies_total'],
                    var_name='Показатель', 
                    value_name='Всего'
                )
                
                df_melted_cumulative['Показатель'] = df_melted_cumulative['Показатель'].map({
                    'views_total': 'Просмотры (всего)',
                    'applies_total': 'Отклики (всего)'
                })
                
                fig_cumulative = px.line(
                    df_melted_cumulative,
                    x='Дата',
                    y='Всего',
                    color='Показатель',
                    markers=True,
                    text='Всего'
                )
                
                fig_cumulative.update_traces(
                    line_shape='spline',
                    textposition='top center',
                    textfont=dict(size=11, color='black')
                )
                
                fig_cumulative.update_traces(
                    selector=dict(name='Просмотры (всего)'),
                    fill='tozeroy',
                    fillcolor='rgba(31, 119, 180, 0.08)',
                    line=dict(width=3, color='#1f77b4')
                )
                
                fig_cumulative.update_traces(
                    selector=dict(name='Отклики (всего)'),
                    fill='tozeroy',
                    fillcolor='rgba(44, 160, 44, 0.08)',
                    line=dict(width=3, color='#2ca02c')
                )
                
                fig_cumulative.update_layout(
                    legend_title_text='',
                    plot_bgcolor='white',
                    paper_bgcolor='white',
                    margin=dict(l=10, r=10, t=20, b=10),
                    height=450,
                    xaxis=dict(showgrid=False, linecolor='#e0e0e0'),
                    yaxis=dict(showgrid=True, gridcolor='#f5f5f5', linecolor='#e0e0e0', title=None)
                )
                fig_cumulative.update_yaxes(rangemode="tozero")
                fig_cumulative.update_xaxes(type='category')
                
                st.plotly_chart(fig_cumulative, use_container_width=True)
            
            st.markdown("---")
            
            # --- ТАБЛИЦА С ДАННЫМИ ---
            st.subheader("📋 История изменений (Таблица)")
            
            table_df = filtered_df.copy()
            table_df['date'] = table_df['date'].dt.strftime('%Y-%m-%d')
            
            table_df = table_df.rename(columns={
                'date': 'Дата',
                'views_total': 'Просмотры (всего)',
                'applies_total': 'Отклики (всего)',
                'calls_total': 'Звонки (всего)',
                'views_daily': 'Просмотры (за день)',
                'applies_daily': 'Отклики (за день)',
                'in_progress_total': 'В работе (резюме)',
                'resumes_total': 'Всего резюме'
            })
            
            columns_to_show = [
                'Дата', 
                'Просмотры (за день)', 'Просмотры (всего)', 
                'Отклики (за день)', 'Отклики (всего)', 
                'Звонки (всего)', 'В работе (резюме)', 'Всего резюме'
            ]
            st.dataframe(table_df[columns_to_show], use_container_width=True)