import streamlit as st
import os
from PIL import Image

def pdf_text_viewer(sections):
    """
    Display academic paper sections in an interactive left panel.
    :param sections: List[Dict] [{'section':..., 'body':..., 'page':...}]
    :return: selected_chunk (body text), selected_section_name
    """
    if not sections:
        st.sidebar.warning("No sections available")
        return "", ""
        
    st.sidebar.header("📄 PDF Sections")
    
    # Create better section options with error handling
    options = []
    for i, s in enumerate(sections):
        try:
            # FIX: Remove +1 since page is already 1-based from chunker
            page_num = s.get('page', 'Unknown')
            section_name = s.get('section', f'Section {i+1}')
            options.append(f"Page {page_num}: {section_name}")
        except Exception as e:
            options.append(f"Section {i+1}: Error loading")
    
    if not options:
        st.sidebar.error("No valid sections found")
        return "", ""
    
    # Section selection with search capability
    selection = st.sidebar.selectbox("Select a section:", options)
    
    try:
        # Get selected chunk
        idx = options.index(selection)
        selected_section = sections[idx]
        selected_chunk = selected_section.get('body', '')
        selected_section_name = selected_section.get('section', 'Unknown Section')
        
        # Enhanced preview with word count
        word_count = len(selected_chunk.split())
        st.sidebar.markdown(f"**📊 Word Count:** {word_count}")
        
        # Better preview formatting
        preview_text = selected_chunk[:400] if selected_chunk else "No content available"
        st.sidebar.markdown(f"**📖 Section Preview:**")
        st.sidebar.text_area("Section Preview", value=preview_text, height=150, disabled=True, key=f"preview_{idx}", label_visibility="collapsed")

        return selected_chunk, selected_section_name
        
    except Exception as e:
        st.sidebar.error(f"Error loading section: {e}")
        return "", ""

def chat_interface():
    """
    Enhanced chat/Q&A interface with predefined prompts and better UX
    :return: user_input (str)
    """
    st.header("🤖 Conversational Research Assistant")
    
    # Quick action buttons for common queries
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        if st.button("📝 Summarize"):
            st.session_state['quick_prompt'] = "Summarize the key points from this section"
    with col2:
        if st.button("🔍 Explain"):
            st.session_state['quick_prompt'] = "Explain this section in simpler terms"
    with col3:
        if st.button("🎯 Key Points"):
            st.session_state['quick_prompt'] = "What are the main contributions discussed here?"
    with col4:
        if st.button("❓ Ask Custom"):
            st.session_state['quick_prompt'] = ""
    
    # Text input area with better UX
    placeholder_text = "Type your question about the paper (e.g., 'What methodology was used?', 'Explain Figure 2', 'Summarize the results')"
    
    # Use session state to handle quick prompts
    if 'quick_prompt' in st.session_state and st.session_state['quick_prompt']:
        user_input = st.text_area(
            "Your Question:", 
            value=st.session_state['quick_prompt'],
            placeholder=placeholder_text,
            height=100
        )
        # Clear the quick prompt after setting
        if st.session_state['quick_prompt'] != "":
            st.session_state['quick_prompt'] = ""
    else:
        user_input = st.text_area(
            "Your Question:", 
            placeholder=placeholder_text,
            height=100
        )
    
    # Enhanced send button with validation
    col1, col2 = st.columns([1, 4])
    with col1:
        send_button = st.button("🚀 Send", type="primary")
    with col2:
        if st.button("🗑️ Clear History"):
            st.session_state['history'] = []
            st.rerun()
    
    # Return input only if button clicked and input is valid
    if send_button and user_input.strip():
        return user_input.strip()
    return None

def display_chat_history(history):
    """
    Enhanced chat history display with better formatting
    :param history: List[Dict] [{'role': 'user'|'assistant', 'content': ...}]
    """
    if not history:
        st.info("💬 Start a conversation by asking a question above!")
        return
        
    st.subheader("💬 Session History")
    
    # Display messages in reverse order (most recent first)
    for i, msg in enumerate(reversed(history)):
        with st.container():
            if msg['role'] == 'user':
                st.markdown(
                    f'<div style="background-color: #e3f2fd; padding: 10px; border-radius: 10px; margin: 5px 0;">'
                    f'<strong>👤 You:</strong><br>{msg["content"]}</div>',
                    unsafe_allow_html=True
                )
            else:
                st.markdown(
                    f'<div style="background-color: #f3e5f5; padding: 10px; border-radius: 10px; margin: 5px 0;">'
                    f'<strong>🤖 Assistant:</strong><br>{msg["content"]}</div>',
                    unsafe_allow_html=True
                )

def display_table_figure_list(tables, figures):
    """
    Enhanced interactive table and figure browser with click-to-query functionality
    """
    if tables:
        st.sidebar.subheader("📊 Tables")
        for i, t in enumerate(tables, 1):
            with st.sidebar.expander(f"Table {i} (Page {t.get('page', 'N/A')})"):
                caption = t.get("caption", "No caption available")
                st.write(caption[:150] + "..." if len(caption) > 150 else caption)
                
                # Quick action buttons for tables
                col1, col2 = st.columns(2)
                with col1:
                    if st.button(f"📊 Query", key=f"table_{i}_query"):
                        st.session_state['quick_prompt'] = f"What does Table {i} show?"
                with col2:
                    if st.button(f"📋 Details", key=f"table_{i}_details"):
                        st.session_state['quick_prompt'] = f"Explain Table {i} in detail"
    
    if figures:
        st.sidebar.subheader("🖼️ Figures")
        for i, f in enumerate(figures, 1):
            with st.sidebar.expander(f"Figure {i} (Page {f.get('page', 'N/A')})"):
                caption = f.get("caption", "No caption available")
                st.write(caption[:150] + "..." if len(caption) > 150 else caption)
                
                # Show thumbnail if image exists
                img_path = f.get("img_path")
                if img_path and os.path.exists(img_path):
                    try:
                        img = Image.open(img_path)
                        st.image(img, width=150)
                    except Exception as e:
                        st.write("📷 Image preview unavailable")
                
                # Quick action buttons for figures
                col1, col2 = st.columns(2)
                with col1:
                    if st.button(f"🖼️ Analyze", key=f"figure_{i}_analyze"):
                        st.session_state['quick_prompt'] = f"Analyze Figure {i}"
                with col2:
                    if st.button(f"📝 Describe", key=f"figure_{i}_describe"):
                        st.session_state['quick_prompt'] = f"Describe what Figure {i} shows"

def display_result(result):
    """
    Enhanced unified display for search results with better formatting and error handling
    """
    try:
        result_type = result.get("type", "text")
        
        # Create result container with styling
        with st.container():
            # Header with result info
            col1, col2, col3 = st.columns([2, 1, 1])
            with col1:
                section = result.get('section', 'Unknown Section')
                st.markdown(f"**📍 {section}**")
            with col2:
                page = result.get('page', 'N/A')
                st.markdown(f"*Page {page}*")
            with col3:
                similarity = 1 - result.get('distance', 0)
                st.markdown(f"*Relevance: {similarity:.1%}*")
            
            # Display content based on type
            if result_type == "figure" and result.get("img_path"):
                img_path = result.get("img_path")
                if os.path.exists(img_path):
                    try:
                        # Display image with caption
                        img = Image.open(img_path)
                        st.image(img, caption=result.get('caption', 'Figure'), use_column_width=True)
                        
                        # Display caption separately for better readability
                        caption = result.get('caption', '')
                        if caption:
                            st.markdown(f"**Caption:** {caption}")
                    except Exception as e:
                        st.error(f"Error loading image: {e}")
                        st.write(f"**Caption:** {result.get('caption', 'No caption available')}")
                else:
                    st.warning("📷 Image file not found")
                    st.write(f"**Caption:** {result.get('caption', 'No caption available')}")
                    
            elif result_type == "table":
                # Enhanced table display
                st.markdown("📊 **Table Content:**")
                caption = result.get('caption', result.get('text', 'No caption available'))
                st.info(caption)
                
            else:
                # Regular text content
                text_content = result.get('text', result.get('body', 'No content available'))
                st.markdown("📄 **Content:**")
                st.write(text_content)
            
            st.markdown("---")  # Separator between results
            
    except Exception as e:
        st.error(f"Error displaying result: {e}")
        st.write(f"Raw result: {result}")

def display_cross_references(cross_refs):
    """
    New function to display cross-references in an organized way
    """
    if not cross_refs:
        return
        
    st.subheader("🔗 Related Sections")
    for i, ref in enumerate(cross_refs, 1):
        with st.expander(f"Reference {i}: {ref.get('section', 'Unknown')} (Page {ref.get('page', 'N/A')})"):
            st.write(f"**Similarity:** {ref.get('similarity', 0):.3f}")
            body = ref.get('body', '')
            if body:
                st.write(body[:300] + "..." if len(body) > 300 else body)

def create_download_link(data, filename, link_text="Download"):
    """
    Utility function to create download links for extracted data
    """
    import base64
    import json
    
    try:
        if isinstance(data, (list, dict)):
            json_data = json.dumps(data, indent=2)
            b64 = base64.b64encode(json_data.encode()).decode()
            href = f'<a href="data:file/json;base64,{b64}" download="{filename}">{link_text}</a>'
        else:
            b64 = base64.b64encode(str(data).encode()).decode()
            href = f'<a href="data:file/txt;base64,{b64}" download="{filename}">{link_text}</a>'
        
        st.markdown(href, unsafe_allow_html=True)
    except Exception as e:
        st.error(f"Error creating download link: {e}")
